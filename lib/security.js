import crypto from 'node:crypto';
import path from 'node:path';

export const SESSION_COOKIE_NAME = 'lex_session';
export const CSRF_COOKIE_NAME = 'lex_csrf';
export const PERSISTENT_TTL_DAYS = 30;
export const EPHEMERAL_TTL_HOURS = 12;
export const STEP_UP_MINUTES = 15;

export const APPROVED_COURT_HOSTS = new Set([
  'sci.gov.in',
  'www.sci.gov.in',
  'api.sci.gov.in',
  'escr.sci.gov.in',
  'highcourtchd.gov.in',
  'www.highcourtchd.gov.in',
  'phhc.gov.in',
  'www.phhc.gov.in',
  'judgments.ecourts.gov.in',
  'ecourts.gov.in',
  'services.ecourts.gov.in',
  'sangrur.dcourts.gov.in',
  'districts.ecourts.gov.in',
  'www.indiacode.nic.in',
  'indiacode.nic.in',
  'egazette.gov.in',
  'www.egazette.gov.in',
  'legislative.gov.in',
  'www.mha.gov.in',
  'mha.gov.in',
  'punjab.gov.in',
  'www.punjab.gov.in',
]);

export const PROTECTED_SELF_PATHS = new Set([
  '.env',
  'data/owner_token.secret',
  'firestore.rules',
  'lib/security.js',
]);

export function sha256Text(text) {
  return crypto.createHash('sha256').update(String(text ?? ''), 'utf8').digest('hex');
}

export function randomToken(bytes = 32) {
  return crypto.randomBytes(bytes).toString('base64url');
}

export function newId(prefix = 'id') {
  return `${prefix}_${crypto.randomBytes(6).toString('hex')}`;
}

export function utcNowIso() {
  return new Date().toISOString();
}

export function timingSafeMatch(a, b) {
  const bufA = Buffer.from(String(a ?? ''), 'utf8');
  const bufB = Buffer.from(String(b ?? ''), 'utf8');
  if (bufA.length === 0 || bufB.length === 0 || bufA.length !== bufB.length) {
    return false;
  }
  return crypto.timingSafeEqual(bufA, bufB);
}

export function verifyOwnerToken(candidate, expected) {
  if (!expected || !candidate) return false;
  return timingSafeMatch(sha256Text(candidate.trim()), sha256Text(expected.trim()));
}

const SECRET_PATTERNS = [
  /AIza[0-9A-Za-z\-_]{20,}/g,
  /ghp_[0-9A-Za-z]{20,}/g,
  /github_pat_[0-9A-Za-z_]{20,}/g,
  /sk-[0-9A-Za-z\-_]{20,}/g,
  /Bearer\s+[0-9A-Za-z\-_.]{16,}/gi,
  /(api[_-]?key|token|secret|password)\s*[:=]\s*["']?[0-9A-Za-z\-_.]{12,}["']?/gi,
];

export function redactSecrets(input) {
  let out = String(input ?? '');
  for (const re of SECRET_PATTERNS) {
    out = out.replace(re, '[REDACTED]');
  }
  return out;
}

const PII_PATTERNS = [
  { reason: 'email_address', re: /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/ },
  { reason: 'indian_phone', re: /(?:\+91[\s-]?)?[6-9]\d{9}\b/ },
  { reason: 'aadhaar_number', re: /\b\d{4}\s\d{4}\s\d{4}\b/ },
  { reason: 'pan_number', re: /\b[A-Z]{5}\d{4}[A-Z]\b/ },
  { reason: 'confidential_marker', re: /\b(privileged client|client secret|case diary|fir copy)\b/i },
];

export function detectConfidentialData(text) {
  const s = String(text ?? '');
  const reasons = [];
  for (const item of PII_PATTERNS) {
    if (item.re.test(s)) reasons.push(item.reason);
  }
  return { blocked: reasons.length > 0, reasons };
}

export function parseCookies(cookieHeader) {
  const out = Object.create(null);
  if (!cookieHeader) return out;
  for (const part of String(cookieHeader).split(';')) {
    const idx = part.indexOf('=');
    if (idx === -1) continue;
    const key = part.slice(0, idx).trim();
    const val = part.slice(idx + 1).trim();
    if (!key) continue;
    try {
      out[key] = decodeURIComponent(val);
    } catch {
      out[key] = val;
    }
  }
  return out;
}

export function verifyCsrf(session, headerToken, { origin, referer, host } = {}) {
  if (!session || !headerToken) return false;
  if (!timingSafeMatch(String(headerToken).trim(), String(session.csrf_token || ''))) {
    return false;
  }
  const source = origin || referer || '';
  if (source && host) {
    try {
      const u = new URL(source);
      if (u.host.toLowerCase() !== String(host).toLowerCase()) {
        return false;
      }
    } catch {
      return false;
    }
  }
  return true;
}

export function inferDeviceLabel(userAgent = '', customLabel = '') {
  const clean = String(customLabel || '').trim().slice(0, 60);
  if (clean) return clean;
  const ua = String(userAgent || '');
  if (/iPhone/i.test(ua)) return 'iPhone Safari';
  if (/iPad/i.test(ua)) return 'iPad Safari';
  if (/Android/i.test(ua)) return 'Android Browser';
  if (/Macintosh|Mac OS/i.test(ua)) return 'macOS Browser';
  if (/Windows/i.test(ua)) return 'Windows Browser';
  return 'Web Browser';
}

export function safeResolveRepoPath(baseDir, relPath = '') {
  const normalizedBase = path.resolve(baseDir);
  const cleaned = String(relPath || '').replace(/^\/+/, '');
  const resolved = path.resolve(normalizedBase, cleaned);
  if (resolved !== normalizedBase && !resolved.startsWith(normalizedBase + path.sep)) {
    return null;
  }
  const rel = path.relative(normalizedBase, resolved).replaceAll('\\', '/');
  if (rel.split('/').some((seg) => seg === '.git' || seg === 'node_modules' || seg === '.env')) {
    return null;
  }
  return { abs: resolved, rel };
}

export function validateOutboundCourtUrl(rawUrl) {
  let u;
  try {
    u = new URL(String(rawUrl || ''));
  } catch {
    return { ok: false, error: 'Invalid URL format.' };
  }
  if (u.protocol !== 'https:') {
    return { ok: false, error: 'Only HTTPS URLs are permitted.' };
  }
  const host = u.hostname.toLowerCase();
  if (!APPROVED_COURT_HOSTS.has(host)) {
    return { ok: false, error: `Host '${host}' is not in the approved official court allowlist.` };
  }
  return { ok: true, url: u };
}
