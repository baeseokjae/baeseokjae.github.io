"""Offline coverage for the verified-publication sender. No external requests."""
import errno
import http.client
import io
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import unittest
import urllib.error
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import notify_publication as n


class Socket:
    def __init__(self, reply):
        self.reply = reply
        self.data = b''

    def sendall(self, data):
        self.data += data

    def makefile(self, *args):
        return io.BytesIO(self.reply)

    def close(self):
        pass


class TransportTests(unittest.TestCase):
    def transport(self, failures=(), reply=None):
        records = self.records = []
        evidence = self.evidence = {}
        if reply is None:
            body = b'{"ok":true,"result":{"message_id":123}}'
            reply = b'HTTP/1.1 200 OK\r\nContent-Length: '+str(len(body)).encode()+b'\r\n\r\n'+body
        sock = self.sock = Socket(reply)

        def connect(conn):
            records.append(conn.host)
            if len(records) <= len(failures):
                raise failures[len(records)-1]
            conn.sock = sock
        with patch.dict(os.environ,{'TELEGRAM_CHAT_ID':'test-chat','TELEGRAM_BOT_TOKEN':'test-secret'},clear=True), \
             patch.object(http.client.HTTPSConnection,'connect',connect), patch.object(n.time,'sleep'):
            return n.telegram_send('test',evidence)

    def test_dns_failure_before_post_can_recover(self):
        result=self.transport([socket.gaierror(socket.EAI_AGAIN,'transient')])
        self.assertEqual(result['result']['message_id'],123)
        self.assertEqual(len(self.records),2)
        self.assertEqual(self.sock.data.count(b'POST /'),1)

    def test_exhausted_connect_has_no_request(self):
        with self.assertRaises(urllib.error.URLError) as cm:
            self.transport([ConnectionRefusedError(errno.ECONNREFUSED,'refused')]*3)
        self.assertEqual(len(self.records),3)
        self.assertEqual(self.sock.data,b'')
        self.assertEqual(self.evidence['stage'],'telegram_connect')
        self.assertEqual(n.diagnostic(cm.exception)['errno'],errno.ECONNREFUSED)

    def test_certificate_failure_is_not_retried(self):
        with self.assertRaises(urllib.error.URLError) as cm:
            self.transport([ssl.SSLCertVerificationError(1,'test-secret')])
        self.assertEqual(len(self.records),1)
        self.assertNotIn('test-secret',json.dumps(n.diagnostic(cm.exception)))

    def test_lost_response_never_repeats_message(self):
        with self.assertRaises(http.client.RemoteDisconnected):
            self.transport(reply=b'')
        self.assertEqual(self.sock.data.count(b'POST /'),1)
        self.assertEqual(len(self.records),1)
        self.assertEqual(self.evidence['stage'],'telegram_request')

    def test_redirect_is_not_followed(self):
        with self.assertRaises(urllib.error.HTTPError):
            self.transport(reply=b'HTTP/1.1 302 Found\r\nLocation: https://example.invalid/test\r\nContent-Length: 0\r\n\r\n')
        self.assertEqual(self.records,['api.telegram.org'])


class LedgerTests(unittest.TestCase):
    def execute(self, api, send):
        self.evidence={}
        with patch.object(n,'github',side_effect=api),patch.object(n.time,'sleep'):
            return n.notify('owner/repo','sha',{'status':'verified','source_commit':'sha'},
                            [{'title':'Example'}],send,evidence=self.evidence)

    @staticmethod
    def missing():
        return urllib.error.HTTPError('https://example.invalid',404,'missing',{},None)

    def test_existing_unknown_ref_never_sends(self):
        result=self.execute([{'object':{'sha':'i'}},{'message':'{"source_commit":"sha","status":"delivery_unknown"}'}],
                            lambda _:self.fail('duplicate'))
        self.assertEqual(result,{'status':'delivery_unknown','reused':True})

    def test_lost_claim_response_stops(self):
        with self.assertRaises(TimeoutError):
            self.execute([self.missing(),{'sha':'intent'},TimeoutError()],lambda _:self.fail('ambiguous claim'))
        self.assertEqual(self.evidence['stage'],'ledger_claim')

    def test_ack_and_message_id_survive_final_ledger_failure(self):
        sends=[]
        with self.assertRaises(TimeoutError):
            self.execute([self.missing(),{'sha':'intent'},{'ref':'ok'},{'sha':'sent'},*[TimeoutError()]*3],
                         lambda text:sends.append(text) or {'ok':True,'result':{'message_id':321}})
        self.assertEqual(len(sends),1)
        self.assertEqual((self.evidence['status'],self.evidence['message_id'],self.evidence['stage']),('sent',321,'ledger_confirm'))

    def test_ledger_retry_does_not_repeat_post(self):
        sends=[]
        result=self.execute([self.missing(),{'sha':'intent'},{'ref':'ok'},{'sha':'sent'},TimeoutError(),{'ref':'ok'}],
                            lambda text:sends.append(text) or {'ok':True,'result':{'message_id':123}})
        self.assertEqual(len(sends),1)
        self.assertEqual((result['message_id'],result['ledger_status']),(123,'recorded'))

    def test_incomplete_ack_is_not_sent(self):
        with self.assertRaises(ValueError):
            self.execute([self.missing(),{'sha':'intent'},{'ref':'ok'}],lambda _: {'ok':True,'result':{}})
        self.assertNotEqual(self.evidence.get('status'),'sent')
