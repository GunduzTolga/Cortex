/**
 * The engine's secret mask (template/.claude/scripts/beyin_v3_secrets.py, BUILTIN_PATTERNS), its fixed-shape token
 * patterns: what the phone writes into the vault goes through it first, as the engine's own writers do. The
 * engine's name=value rules (PASSWORD=…) are not carried over yet; a value with a known token shape is masked
 * wherever it stands. A match becomes `[REDACTED]`, as in the engine.
 */

const PATTERNS: RegExp[] = [
  // A user name and password in an address: https://user:pass@host.
  /(?<=:\/\/)[^/\s?#:]*:[^/\s?#]*(?=@[^/\s?#@]+)/g,
  /\bgh(?:p|o|u|s|r)_[A-Za-z0-9]{20,255}\b/g,
  /\bgithub_pat_[A-Za-z0-9_]{20,255}\b/g,
  /\bhf_[A-Za-z0-9]{34}(?![A-Za-z0-9])/g,
  /\bsk-[A-Za-z0-9_-]{20,255}(?![A-Za-z0-9_-])/g,
  /\b(?:AKIA|ASIA)[A-Z0-9]{16}\b/g,
  // A whole private key, up to its own END line, never past the next BEGIN or END.
  /-----BEGIN ([A-Z0-9 ]*PRIVATE KEY)-----(?:(?!-----(?:BEGIN|END) )[\s\S])*-----END \1-----/g,
  // A key cut short (no END line): its base64 body lines go with it, up to the first line that is not base64.
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----(?:[ \t]*\r?\n[ \t]*(?:Proc-Type:|DEK-Info:)[^\r\n]*){0,2}(?:[ \t]*\r?\n(?=[ \t]*\r?\n))?(?:[ \t]*\r?\n[ \t]*[A-Za-z0-9+/]{4,}={0,2}(?=[ \t]*(?:\r?\n|$)))*(?:[ \t]*\r?\n[ \t]*-----END [A-Z0-9 ]*PRIVATE KEY-----)?/g,
  /\bauthorization[ \t]*:[ \t]*token[ \t]+[A-Za-z0-9._~+/=-]{8,}/gi,
  /\bglpat-[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_-])/g,
  /\bbearer\s+[A-Za-z0-9._~+/=-]{20,}/gi,
  /\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,255}\b/g,
  /\bxox[abeoprs]-[0-9]+-[A-Za-z0-9-]{8,255}\b/g,
  /\bxapp-[0-9]+-[A-Za-z0-9-]{8,255}\b/g,
  /(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{35}(?![A-Za-z0-9_-])/g,
  /\bnpm_[A-Za-z0-9]{36}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_.-])SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_.-])eyJ[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]{10,}){2}(?:\.[A-Za-z0-9_-]+){0,2}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_.-])[MNO][A-Za-z0-9_-]{22,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])/g,
];

/** The text with every known secret shape replaced by `[REDACTED]`, and how many were. */
export function redact(text: string): { text: string; count: number } {
  let result = text;
  let count = 0;
  for (const pattern of PATTERNS) {
    result = result.replace(pattern, () => {
      count += 1;
      return '[REDACTED]';
    });
  }
  return { text: result, count };
}
