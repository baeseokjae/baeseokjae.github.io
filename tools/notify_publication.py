"""Notify only a verified new publication; persist send intent before the request.

An uncertain send is never retried automatically. The ledger contains only
publication identifiers and delivery state, never chat credentials or contents.
"""
import errno
import html
import http.client
import json
import os
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime,timezone
from pathlib import Path
import yaml


def github(repo,path,method='GET',body=None):
    token=os.environ['GH_TOKEN']
    req=urllib.request.Request('https://api.github.com/repos/'+repo+'/'+path,method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=25) as res:return json.load(res)


def diagnostic(exc):
    # Never serialize URLs, request bodies, proxy addresses or exception text.
    reason = getattr(exc, 'reason', exc)
    data = {'error_type': type(exc).__name__}
    if isinstance(exc, urllib.error.HTTPError):
        return {**data, 'category': 'http_response', 'http_status': exc.code}
    if isinstance(reason, ssl.SSLCertVerificationError): category = 'tls_certificate'
    elif isinstance(reason, socket.gaierror): category = 'dns'
    elif isinstance(reason, TimeoutError): category = 'timeout'
    elif isinstance(reason, ssl.SSLError): category = 'tls'
    elif isinstance(reason, ConnectionError): category = 'connection'
    elif isinstance(reason, json.JSONDecodeError): category = 'invalid_json'
    else: category = 'other'
    data['category'] = category
    if isinstance(reason, OSError) and type(reason.errno) is int:
        data['errno'] = reason.errno
    return data


def transient_connect(exc):
    if isinstance(exc, socket.gaierror):
        return exc.errno == socket.EAI_AGAIN
    if isinstance(exc, ssl.SSLError):
        return False
    return isinstance(exc, TimeoutError) or getattr(exc,'errno',None) in {
        errno.ECONNRESET, errno.ECONNREFUSED, errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ETIMEDOUT}


def telegram_send(text, evidence):
    class Connection(http.client.HTTPSConnection):
        def connect(self):
            # urllib has configured any proxy tunnel. Only opening the socket,
            # tunnel and TLS handshake may repeat. No origin POST has begun.
            for attempt in (1, 2, 3):
                evidence.update(stage='telegram_connect', connect_attempts=attempt)
                try:
                    super().connect()
                except OSError as exc:
                    if self.sock is not None:
                        self.sock.close()
                        self.sock = None
                    if attempt == 3 or not transient_connect(exc):
                        raise
                    time.sleep(attempt)
                else:
                    evidence['stage'] = 'telegram_request'
                    return

    class Transport(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(Connection, req, context=self._context)

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    body = urllib.parse.urlencode({'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':text,'parse_mode':'HTML'}).encode()
    request = urllib.request.Request('https://api.telegram.org/bot'+os.environ['TELEGRAM_BOT_TOKEN']+'/sendMessage', data=body)
    with urllib.request.build_opener(Transport(), NoRedirect()).open(request, timeout=12) as response:
        evidence['stage'] = 'telegram_response'
        return json.load(response)


def ledger_call(phase, evidence, operation, *, repeat=False):
    evidence['stage'] = phase
    for attempt in (1, 2, 3):
        try:
            return operation()
        except (OSError, http.client.HTTPException) as exc:
            if not repeat or attempt == 3:
                raise
            if isinstance(exc, urllib.error.HTTPError):
                if exc.code not in (502, 503, 504):
                    raise
            elif not (transient_connect(getattr(exc, 'reason', exc)) or isinstance(exc, http.client.RemoteDisconnected)):
                raise
            time.sleep(attempt)


def notify(repo,commit,verification,posts,send=None,*,evidence=None):
    evidence = {} if evidence is None else evidence
    if verification.get('status')!='verified' or verification.get('source_commit')!=commit:
        raise ValueError('Notification requires exact public verification')
    if not posts:return {'status':'not_required'}
    ref='tags/rockb-notify-'+commit
    try:
        existing=ledger_call('ledger_lookup',evidence,lambda:github(repo,'git/ref/'+ref),repeat=True)
    except urllib.error.HTTPError as exc:
        if exc.code!=404:raise
        existing=None
    if existing:
        tag=ledger_call('ledger_read',evidence,lambda:github(repo,'git/tags/'+existing['object']['sha']),repeat=True);receipt=json.loads(tag['message'])
        if receipt.get('source_commit')!=commit:raise ValueError('Notification ledger identity differs')
        return {'status':receipt['status'],'reused':True}
    receipt={'version':1,'source_commit':commit,'status':'delivery_unknown','at':datetime.now(timezone.utc).isoformat()}
    def tag_for(value):
        return github(repo,'git/tags','POST',{'tag':'rockb-notify-'+commit,'message':json.dumps(value),
                    'object':commit,'type':'commit'})['sha']
    intent=ledger_call('ledger_intent_object',evidence,lambda:tag_for(receipt),repeat=True)
    # If this POST loses its response, stop; retry reads the durable ref first.
    ledger_call('ledger_claim',evidence,lambda:github(repo,'git/refs','POST',{'ref':'refs/'+ref,'sha':intent}))
    title=html.escape(posts[0]['title'])
    text=('📝 <b>New post published</b>\n'+title if len(posts)==1 else
          f'📝 <b>{len(posts)} new posts published</b>\n'+title+f' (and {len(posts)-1} more)')
    text+='\n\n🔗 https://baeseokjae.github.io/'
    evidence['stage']='telegram_request'
    response = telegram_send(text,evidence) if send is None else send(text)
    evidence['stage']='telegram_ack'
    message_id=response.get('result',{}).get('message_id')
    if response.get('ok') is not True or type(message_id) is not int or message_id<=0:
        raise ValueError('No valid Telegram acknowledgement')
    evidence.update(status='sent',message_id=message_id,ledger_status='pending')
    sent={**receipt,'status':'sent','at':datetime.now(timezone.utc).isoformat()}
    # A known acknowledgement must survive any subsequent GitHub API error.
    # These retries write only the ledger. They never re-enter sendMessage.
    tag=ledger_call('ledger_sent_object',evidence,lambda:tag_for(sent),repeat=True)
    ledger_call('ledger_confirm',evidence,lambda:github(repo,'git/refs/'+ref,'PATCH',{'sha':tag,'force':True}),repeat=True)
    return {**evidence,'ledger_status':'recorded','stage':'complete'}



if __name__=='__main__':
    evidence={'stage':'local_preflight'}
    try:
        commit=os.environ['GITHUB_SHA'];repo=os.environ['GITHUB_REPOSITORY']
        paths=subprocess.check_output(['git','diff',commit+'^',commit,'--name-only','--diff-filter=A','--','content/posts'],text=True).splitlines()
        posts=[]
        for path in paths:
            if path.endswith('.md'):
                meta=yaml.safe_load(Path(path).read_text().split('---\n',2)[1])
                posts.append({'title':str(meta['title'])})
        result=notify(repo,commit,json.loads(Path('live-verification.json').read_text()),posts,evidence=evidence)
        Path('notification-receipt.json').write_text(json.dumps(result)+'\n')
        print(json.dumps(result))
        if result['status']=='delivery_unknown':raise SystemExit(1)
    except Exception as exc:
        # Exceptions from an HTTP client can contain credentials in the URL.
        Path('notification-receipt.json').write_text(json.dumps({'status':'delivery_unknown',**evidence,**diagnostic(exc)})+'\n')
        raise SystemExit('Notification delivery needs reconciliation: '+type(exc).__name__)
