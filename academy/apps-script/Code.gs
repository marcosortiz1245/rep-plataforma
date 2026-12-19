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
  // Signed connectivity check. No recipient, body, cache write or send.
  if (kind === 'probe') {
    if (!/^[\da-f]{32}$/.test(id) || to !== '' || body !== '' ||
        !Number.isSafeInteger(timestamp) || Math.abs(Date.now()/1000 - timestamp) > 180)
      return reject('invalid');
    try {
      return reply({ok: true, id, probe: true, available: MailApp.getRemainingDailyQuota() > 0});
    } catch (error) {
      return reject('permission', id);
    }
  }
  if (!/^[\da-f]{32}$/.test(id) || !Object.prototype.hasOwnProperty.call(REP_SUBJECTS, kind)
      || typeof to !== 'string' || to.length > 254 || !/^[\w.!#$%&'*+/=?^\x60{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+$/i.test(to)
      || typeof body !== 'string' || body.length > 6000
      || !Number.isSafeInteger(timestamp) || Math.abs(Date.now()/1000 - timestamp) > 180) {
    return reject('invalid');
  }

  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return reject('busy', id);
  try {
    const cache = CacheService.getScriptCache();
    if (cache.get(id) === 'accepted') return reply({ok: true, id});
    if (cache.get(id) === 'sending') return reject('review', id);
    if (MailApp.getRemainingDailyQuota() < 1) return reject('quota', id);
    cache.put(id, 'sending', 600);
    MailApp.sendEmail({to, subject: REP_SUBJECTS[kind], body, name: 'REP Academy'});
    cache.put(id, 'accepted', 600);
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

// Run manually in the institutional editor. Never called from doPost.
function revisarAcademy() {
  const endpoint = ScriptApp.getService().getUrl() || '';
  const deployed = /^https:\/\/script\.google\.com\/macros\/s\/[\w-]+\/exec$/.test(endpoint);
  const configured = PropertiesService.getScriptProperties()
    .getProperty('REP_ACADEMY_MAIL_SECRET');
  let quota;
  try {
    quota = MailApp.getRemainingDailyQuota() > 0 ? 'disponible' : 'agotada';
  } catch (error) {
    quota = 'por verificar';
  }
  const summary = {
    despliegue: deployed ? 'URL /exec encontrada' : 'Revisar Implementar > Gestionar implementaciones',
    claveConfigurada: Boolean(configured && configured.length >= 32),
    cuota: quota
  };
  console.log(JSON.stringify(summary));
  return summary;
}
