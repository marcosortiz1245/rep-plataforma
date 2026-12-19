"""Exercise the Python transport and actual Code.gs with offline Google service doubles."""
from io import BytesIO
import json
from pathlib import Path
import secrets
import subprocess
import unittest
from unittest.mock import patch
from . import mail

HARNESS = """
const crypto=require('node:crypto');
const {secret,envelope,quota}=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const PropertiesService={getScriptProperties:()=>({getProperty:()=>secret})};
const Utilities={Charset:{UTF_8:'utf8'},computeHmacSha256Signature:(data,key)=>
  Array.from(crypto.createHmac('sha256',key).update(data).digest())};
const ContentService={MimeType:{JSON:1},createTextOutput:text=>({setMimeType:()=>JSON.parse(text)})};
const LockService={getScriptLock:()=>({tryLock:()=>true,releaseLock:()=>{}})};
const cache=new Map();
const CacheService={getScriptCache:()=>({get:k=>cache.get(k),put:(k,v)=>cache.set(k,v)})};
const sent=[];
const MailApp={getRemainingDailyQuota:()=>quota,sendEmail:m=>sent.push(m)};
"""
EXECUTE = """
const call=()=>doPost({postData:{contents:JSON.stringify(envelope)}});
const result=call(), repeated=call();
console.log(JSON.stringify({result,repeated,sent}));
"""


class BridgeTest(unittest.TestCase):
    def test_protocol(self):
        js = HARNESS + (Path(__file__).parent/"apps-script/Code.gs").read_text() + EXECUTE
        secret = secrets.token_hex(32)
        url = "https://script.google.com/macros/s/TEST_ONLY/exec"

        def local(request, timeout):
            data = {"secret": server_secret, "quota": quota, "envelope": json.loads(request.data)}
            result = json.loads(subprocess.check_output(["node", "-e", js],
                                input=json.dumps(data).encode(), timeout=10))
            self.assertEqual(result["result"], result["repeated"])
            self.assertEqual(len(result["sent"]), int(expected == "accepted"))
            reply = BytesIO(json.dumps(result["result"]).encode())
            reply.url = url
            return reply

        with patch.object(mail, "urlopen", local):
            for kind, quota, server_secret, expected in [
                    ("probe", 1, secret, "ready"), ("probe", 0, secret, "quota"),
                    ("probe", 1, "0"*64, "review"), ("welcome", 0, secret, "queued"),
                    ("verify", 1, secret, "accepted"), ("quote", 1, secret, "accepted"),
                    ("welcome", 1, secret, "accepted")]:
                with self.subTest(kind=kind, expected=expected):
                    actual = mail.dispatch(url, secret, job=secrets.token_hex(16), kind=kind,
                                           email="" if kind=="probe" else "qa@example.test",
                                           body="" if kind=="probe" else "Inscripción de prueba")
                    self.assertEqual(actual, expected)

    def test_editor_diagnostic(self):
        script = (Path(__file__).parent/"apps-script/Code.gs").read_text()
        runner = """
const ScriptApp={getService:()=>({getUrl:()=>envelope})};
revisarAcademy();
if(sent.length)throw Error('Unexpected send');
"""
        for url, quota in [("", 0), ("https://script.google.com/macros/s/SYNTHETIC/exec", 5)]:
            secret = secrets.token_hex(32)
            data = {"secret":secret, "envelope":url, "quota":quota}
            output = subprocess.check_output(["node", "-e", HARNESS+script+runner],
                                             input=json.dumps(data).encode(), timeout=10).decode()
            self.assertNotIn(secret, output)
            self.assertNotIn("SYNTHETIC", output)
            summary = json.loads(output)
            self.assertEqual(summary["cuota"], "disponible" if quota else "agotada")
            self.assertEqual("encontrada" in summary["despliegue"], bool(url))

    def test_institutional_qa_only(self):
        script = (Path(__file__).parent/"bridge-qa/Code.gs").read_text()
        self.assertNotIn("sendEmail", script)
        secret = secrets.token_hex(32)
        def local(request, timeout):
            data = {"secret":secret,"envelope":json.loads(request.data),"quota":10}
            output = subprocess.check_output(["node","-e",HARNESS+script+EXECUTE],
                                             input=json.dumps(data).encode(),timeout=10)
            result = json.loads(output)
            self.assertFalse(result["sent"])
            self.assertEqual(result["result"], result["repeated"])
            if kind != "probe":
                self.assertEqual(result["result"]["error"], "test_only")
            reply = BytesIO(json.dumps(result["result"]).encode())
            reply.url = url
            return reply
        url = "https://script.google.com/macros/s/TEST_ONLY/exec"
        with patch.object(mail,"urlopen",local):
            for kind in ("verify","welcome","quote","probe"):
                result = mail.dispatch(url,secret,job=secrets.token_hex(16),kind=kind,
                                       email="" if kind=="probe" else "qa@example.test",body="")
                self.assertEqual(result, "ready" if kind=="probe" else "review")
