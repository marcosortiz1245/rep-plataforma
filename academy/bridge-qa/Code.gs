const REP_SUBJECTS = {
  verify: 'Verifica tu correo en REP Academy',
  quote: 'Instrucciones de REP Academy',
  welcome: 'Bienvenida a REP Academy'
};

function doPost(event) {
  const reject = (error, id = '') => reply({ok: false, error, id});
  const raw = event && event.postData && event.postData.contents;
  if (!raw || raw.length > 24000) return reject('invalid');

  let envelope;
  let message;
  try {
    envelope = JSON.parse(raw);
    if (typeof envelope.payload !== 'string' || !/^[\da-f]{64}$/.test(envelope.signature)) {
      return reject('invalid');
    }
    const secret = PropertiesService.getScriptProperties().getProperty('REP_ACADEMY_MAIL_SECRET');
    if (!secret || secret.length < 32) return reject('unconfigured');

    const digest = Utilities.computeHmacSha256Signature(envelope.payload, secret, Utilities.Charset.UTF_8);
    const expected = digest.map(byte => (byte & 255).toString(16).padStart(2, '0')).join('');
    let difference = 0;
    for (let i = 0; i < expected.length; i++) {
      difference |= expected.charCodeAt(i) ^ envelope.signature.charCodeAt(i);
    }
    if (difference !== 0) return reject('invalid');
    message = JSON.parse(envelope.payload);
  } catch (error) {
    return reject('invalid');
  }

  const {id, kind, to, body, timestamp} = message;
  // REP Academy QA: only signed checks, never deliver messages.
  if (kind !== 'probe') return reject('test_only');
  if (!/^[\da-f]{32}$/.test(id) || to !== '' || body !== '' ||
      !Number.isSafeInteger(timestamp) || Math.abs(Date.now()/1000 - timestamp) > 180)
    return reject('invalid');
  try {
    return reply({ok: true, id, probe: true, available: MailApp.getRemainingDailyQuota() > 0});
  } catch (error) {
    return reject('permission', id);
  }
}

function reply(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(ContentService.MimeType.JSON);
}

function doGet() {
  return reply({service:'rep-academy', mode:'qa', delivery:false});
}
