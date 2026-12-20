const REP_SUBJECTS = {
  verify: 'Verifica tu correo en REP Academy',
  quote: 'Instrucciones de REP Academy',
  welcome: 'Bienvenida a REP Academy',
  profile_verify: 'Activa tu perfil en REP Academy',
  profile_reset: 'Recupera tu acceso a REP Academy'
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

  if (!message || typeof message !== 'object' || Array.isArray(message)) return reject('invalid');
  const {id, kind, to, body, timestamp} = message;
  if (typeof id !== 'string' || !/^[\da-f]{32}$/.test(id) || !Object.prototype.hasOwnProperty.call(REP_SUBJECTS, kind)
      || typeof to !== 'string' || to.length > 254 || !/^[\w.!#$%&'*+/=?^\x60{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+$/i.test(to)
      || typeof body !== 'string' || body.length > 6000
      || !Number.isSafeInteger(timestamp) || Math.abs(Date.now()/1000 - timestamp) > 180) {
    return reject('invalid');
  }

  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return reject('busy', id);
  try {
    const properties = PropertiesService.getScriptProperties();
    const key = 'rep_mail_' + id;
    const state = properties.getProperty(key);
    if (state === 'accepted') return reply({ok: true, id});
    if (state) return reject('review', id);
    if (MailApp.getRemainingDailyQuota() < 1) return reject('quota', id);
    properties.setProperty(key, 'sending');
    MailApp.sendEmail({to, subject: REP_SUBJECTS[kind], body, name: 'REP Academy'});
    properties.setProperty(key, 'accepted');
    return reply({ok: true, id});
  } catch (error) {
    return reject('review', id);
  } finally {
    lock.releaseLock();
  }
}

function reply(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(ContentService.MimeType.JSON);
}
