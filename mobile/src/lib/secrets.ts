/**
 * The engine's secret mask (template/.claude/scripts/beyin_v3_secrets.py, BUILTIN_PATTERNS), its fixed-shape token
 * patterns: what the phone writes into the vault, and what a model reads of it, goes through it first, as the engine's
 * own writers and readers do. A value with a known token shape is masked wherever it stands; one that only its label
 * tells (şifre: …) by secretLabels.ts. A match becomes `[REDACTED]`, as in the engine.
 */
import { labelledValues } from './secretLabels';

const MASK = '[REDACTED]';

const PATTERNS: RegExp[] = [
  // An Azure SAS address carries its HMAC as sig=; a signature is at least 16 characters, so sig=short stays text.
  // The mask stops at the end of the encoded signature, so a fragment or markup after it stays.
  /(?<=[?&])sig=[^&\s#<>"'`)]{16,}/gi,
  // A user name and password in an address: https://user:pass@host.
  /(?<=:\/\/)[^/\s?#:]*:[^/\s?#]*(?=@[^/\s?#@]+)/g,
  // A GitHub App installation token since 2026 (ghs_APPID_JWT) before the short form, which would leave its rest readable.
  /(?<![A-Za-z0-9_])ghs_[A-Za-z0-9_-]{16,1000}(?:\.[A-Za-z0-9_-]{16,1000}){2}(?![A-Za-z0-9_-])/g,
  /\bgh(?:p|o|u|s|r)_[A-Za-z0-9]{20,255}\b/g,
  /\bgithub_pat_[A-Za-z0-9_]{20,255}\b/g,
  /\bhf_[A-Za-z0-9]{34}(?![A-Za-z0-9])/g,
  /\bsk-[A-Za-z0-9_-]{20,255}(?![A-Za-z0-9_-])/g,
  /\b(?:AKIA|ASIA)[A-Z0-9]{16}\b/g,
  // A whole private key, up to its own END line, never past the next BEGIN or END.
  /-----BEGIN ([A-Z0-9 ]*PRIVATE KEY)-----(?:(?!-----(?:BEGIN|END) )[\s\S])*-----END \1-----/g,
  // A key cut short (no END line): its base64 body lines go with it, up to the first line that is not base64.
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----(?:[ \t]*\r?\n[ \t]*(?:Proc-Type:|DEK-Info:)[^\r\n]*){0,2}(?:[ \t]*\r?\n(?=[ \t]*\r?\n))?(?:[ \t]*\r?\n[ \t]*[A-Za-z0-9+/]{4,}={0,2}(?=[ \t]*(?:\r?\n|$)))*(?:[ \t]*\r?\n[ \t]*-----END [A-Z0-9 ]*PRIVATE KEY-----)?/g,
  // "Authorization: token …", and "Authorization: apikey …" up to the line end or its shell or Markdown quote, so
  // the prose "Authorization: API-Key credentials are required." stays text.
  /\bauthorization[ \t]*:[ \t]*(?:token[ \t]+[A-Za-z0-9._~+/=-]{8,}|api-?key[ \t]+[A-Za-z0-9._~+/=-]{8,}(?=[ \t]*(?:\r?\n|$|["'`])))/gi,
  /\bglpat-[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_-])/g,
  /\bbearer\s+[A-Za-z0-9._~+/=-]{20,}/gi,
  /\b[sr]k_(?:live|test|prod)_[A-Za-z0-9]{16,255}\b/g,
  /\bxox[abeoprs]-[0-9]+-[A-Za-z0-9-]{8,255}\b/g,
  /\bxapp-[0-9]+-[A-Za-z0-9-]{8,255}\b/g,
  /(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{35}(?![A-Za-z0-9_-])/g,
  /\bnpm_[A-Za-z0-9]{36}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_.-])SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_.-])eyJ[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]{10,}){2}(?:\.[A-Za-z0-9_-]+){0,2}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_.-])[MNO][A-Za-z0-9_-]{22,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])/g,
  // From AvenoxBeyin 3.20.0-3.21.0 (MIT License, Copyright (c) 2026 Avenox), following the gitleaks default rules.
  // A webhook address is its own credential: anyone holding the path can post, so the path is masked whole.
  /(?<![A-Za-z0-9_])hooks\.slack\.com\/(?:services|workflows|triggers)\/[A-Za-z0-9+/]{43,120}(?![A-Za-z0-9+/])/g,
  /(?<![A-Za-z0-9_])discord(?:app)?\.com\/api(?:\/v[0-9]{1,2})?\/webhooks\/[0-9]{17,20}\/[A-Za-z0-9_-]{60,80}(?![A-Za-z0-9_-])/g,
  // Telegram bot token: the bot id, a colon and 35 characters that start with A.
  /(?<![A-Za-z0-9_:])[0-9]{5,16}:A[A-Za-z0-9_-]{34}(?![A-Za-z0-9_-])/g,
  // Shopify, DigitalOcean, PyPI, Linear, Doppler and Notion.
  /(?<![A-Za-z0-9_])shp(?:at|ca|pa|ss)_[a-fA-F0-9]{32}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])do[opr]_v1_[a-f0-9]{64}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,1000}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])lin_api_[A-Za-z0-9]{40}(?![A-Za-z0-9])/g,
  // Doppler names the token type after dp.; a service token also names its config (dp.st.prd.<key>).
  // This and sntrys_ below are from AvenoxBeyin 3.30.0 (#1685, #1686), MIT License, Copyright (c) 2026 Avenox.
  /(?<![A-Za-z0-9_])dp\.(?:pt|st(?:\.[a-z0-9_-]{2,35})?|sa|said|ct|scim|audit)\.[A-Za-z0-9]{40,44}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])ntn_[0-9]{11}[A-Za-z0-9]{35}(?![A-Za-z0-9])/g,
  // Perplexity, HashiCorp Vault and Terraform Cloud, GitLab tokens other than glpat-, Grafana, age, Sentry,
  // PlanetScale (a token may hold dots but does not end in one, so a sentence's period stays outside), Postman,
  // Pulumi, Heroku, Databricks, 1Password, Prefect, Infracost, ReadMe, Artifactory, Dynatrace and Scalingo.
  /(?<![A-Za-z0-9_])pplx-[A-Za-z0-9]{48}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])hv(?:s\.[A-Za-z0-9_-]{90,120}|b\.[A-Za-z0-9_-]{138,300})(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9])[A-Za-z0-9]{14}\.atlasv1\.[A-Za-z0-9_=-]{60,70}(?![A-Za-z0-9_=-])/g,
  /(?<![A-Za-z0-9_])gl(?:(?:rt|dt|ft|soat|ffct|cbt|imt|agent)-[A-Za-z0-9_-]{20,}|ptt-[a-f0-9]{40}|oas-[A-Za-z0-9_-]{64})(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])gl(?:c_[A-Za-z0-9+/]{32,400}={0,3}|sa_[A-Za-z0-9]{32}_[A-Fa-f0-9]{8})(?![A-Za-z0-9+/=_])/g,
  /(?<![A-Za-z0-9_])AGE-SECRET-KEY-1[QPZRY9X8GF2TVDW0S3JN54KHCE6MUA7L]{58}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])sntryu_[a-f0-9]{64}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])sntrys_eyJ[A-Za-z0-9+/]{40,400}={0,2}_[A-Za-z0-9+/]{43}(?![A-Za-z0-9+/=_])/g,
  /(?<![A-Za-z0-9_])pscale_(?:tkn|pw|oauth)_[A-Za-z0-9_=.-]{31,63}[A-Za-z0-9_=-](?![A-Za-z0-9_=-]|\.+[A-Za-z0-9_=-])/g,
  /(?<![A-Za-z0-9_])PMAK-[a-fA-F0-9]{24}-[a-fA-F0-9]{34}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])pul-[a-f0-9]{40}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])HRKU-AA[A-Za-z0-9_-]{58}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])dapi[a-f0-9]{32}(?:-[0-9])?(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])ops_eyJ[A-Za-z0-9+/]{250,}={0,3}/g,
  /(?<![A-Za-z0-9_])pnu_[A-Za-z0-9]{36}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])ico-[A-Za-z0-9]{32}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])rdme_[a-z0-9]{70}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])AKCp[A-Za-z0-9]{69}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])dt0c01\.[A-Za-z0-9]{24}\.[A-Za-z0-9]{64}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])tk-us-[A-Za-z0-9_-]{48}(?![A-Za-z0-9_-])/g,
  // Twilio, Atlassian, Brevo, RubyGems, Alibaba, Fly.io, Clojars, Hugging Face org, OpenShift, EasyPost, Duffel,
  // Shippo, Frame.io, Square and Adobe.
  /(?<![A-Za-z0-9_])SK[0-9a-fA-F]{32}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])ATATT3[A-Za-z0-9_=-]{186}(?![A-Za-z0-9_=-])/g,
  /(?<![A-Za-z0-9_])xkeysib-[a-f0-9]{64}-[A-Za-z0-9]{16}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])rubygems_[a-f0-9]{48}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])LTAI[A-Za-z0-9]{20}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])f(?:o1_[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])|m(?:1[ar]|2)_[A-Za-z0-9+/]{100,}={0,3}(?![A-Za-z0-9+/=]))/g,
  /(?<![A-Za-z0-9_])CLOJARS_[A-Za-z0-9]{60}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])api_org_[A-Za-z]{34}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])sha256~[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])EZAK[A-Za-z0-9]{54}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])duffel_(?:test|live)_[A-Za-z0-9_=-]{43}(?![A-Za-z0-9_=-])/g,
  /(?<![A-Za-z0-9_])shippo_(?:live|test)_[a-fA-F0-9]{40}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])fio-u-[A-Za-z0-9_=-]{64}(?![A-Za-z0-9_=-])/g,
  /(?<![A-Za-z0-9_])EAAA[A-Za-z0-9_-]{22,60}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])sq0atp-[A-Za-z0-9_-]{22,60}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])p8e-[A-Za-z0-9]{32}(?![A-Za-z0-9])/g,
  // Azure AD client secret: three characters, a digit, Q~ and 31 to 34 more. The four characters before Q~ stay:
  // the first three are the hint the Azure portal itself shows for every secret.
  /(?<=(?<![A-Za-z0-9_~.-])[A-Za-z0-9_~.]{3}\d)Q~[A-Za-z0-9_~.-]{31,34}(?![A-Za-z0-9_~.-])/g,
  // A Google OAuth client secret, a Stripe or Svix webhook signing secret and a Supabase secret key.
  /(?<![A-Za-z0-9_])GOCSPX-[A-Za-z0-9_-]{28}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])whsec_[A-Za-z0-9+/]{24,100}={0,2}(?![A-Za-z0-9+/=])/g,
  /(?<![A-Za-z0-9_])sb_secret_[A-Za-z0-9_-]{20,100}(?![A-Za-z0-9_-])/g,
  // From AvenoxBeyin 3.42.3, MIT License, Copyright (c) 2026 Avenox. The newer Google AI
  // Studio keys, Cloudflare, Vercel, Tavily, Figma, ElevenLabs, Resend, Pinecone, Cerebras, Neon, PostHog,
  // LangSmith, Airtable, Tailscale and Amazon Bedrock. Where a key may hold _ and - it needs a digit and a capital too.
  /(?<![A-Za-z0-9_])AQ\.Ab[A-Za-z0-9_-]{40,}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])cf(?:ut|at|k|ast)_[A-Za-z0-9]{40}[a-f0-9]{8}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])vc[aikpr]_(?=[A-Za-z_-]*[0-9])(?=[a-z0-9_-]*[A-Z])[A-Za-z0-9_-]{56}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])tvly-(?:[A-Za-z0-9]{3,6}-)?[A-Za-z0-9]{32,42}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])figd_(?=[A-Za-z_-]*[0-9])(?=[a-z0-9_-]*[A-Z])[A-Za-z0-9_-]{38,42}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])sk_[a-f0-9]{48}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])re_[1-9A-HJ-NP-Za-km-z]{8}_[1-9A-HJ-NP-Za-km-z]{24}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])pcsk_[A-Za-z0-9]{5,6}_[A-Za-z0-9]{63}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])csk-[a-z0-9]{48}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])napi_[A-Za-z0-9]{64}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])phx_(?=[A-Za-z_-]*[0-9])(?=[a-z0-9_-]*[A-Z])[A-Za-z0-9_-]{41,49}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])lsv2_(?:pt|sk)_[a-f0-9]{32}_[a-f0-9]{10}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])pat[A-Za-z0-9]{14}\.[a-f0-9]{64}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])tskey-(?:[a-z]+-)?k[A-Za-z0-9]{4,16}CNTRL-[A-Za-z0-9]{20,40}(?![A-Za-z0-9])/g,
  /(?<![A-Za-z0-9_])ABSK[A-Za-z0-9+/]{109,269}={0,2}(?![A-Za-z0-9+/=])/g,
];

/**
 * From AvenoxBeyin 3.22.0 (MIT License, Copyright (c) 2026 Avenox): Groq, xAI, Replicate, NVIDIA, Docker Hub,
 * Supabase and Google OAuth access tokens. The fixed length keeps model and package names such as xai-grok-4 out.
 * These are found in the original text, one family member also inside another, and their spans are joined with
 * the other masks: a token can hold another one (nvapi-…-sk-…), and the masks one after another would leave the
 * rest of the outer token showing.
 */
const PROVIDER_TOKENS: RegExp[] = [
  /(?<![A-Za-z0-9_])gsk_[A-Za-z0-9]{52}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])xai-[A-Za-z0-9_]{80}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])r8_[A-Za-z0-9_-]{37}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])nvapi-[A-Za-z0-9_-]{64}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])dckr_pat_[A-Za-z0-9_-]{27}(?![A-Za-z0-9_-])/g,
  /(?<![A-Za-z0-9_])sbp_[a-z0-9]{40}(?![A-Za-z0-9_])/g,
  /(?<![A-Za-z0-9_])ya29\.[A-Za-z0-9_-]{10,}(?![A-Za-z0-9_-])/g,
];

type Span = [number, number];

function providerSpans(text: string): Span[] {
  const spans: Span[] = [];
  for (const pattern of PROVIDER_TOKENS) {
    pattern.lastIndex = 0;
    for (let match = pattern.exec(text); match; match = pattern.exec(text)) {
      spans.push([match.index, match.index + match[0].length]);
      // Another token of the same family can start inside this one.
      pattern.lastIndex = match.index + 1;
    }
  }
  return spans;
}

function merge(spans: Span[]): Span[] {
  const merged: Span[] = [];
  for (const [start, stop] of [...spans].sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    const last = merged[merged.length - 1];
    if (last && start < last[1]) last[1] = Math.max(last[1], stop);
    else merged.push([start, stop]);
  }
  return merged;
}

const covered = (spans: Span[]) => spans.reduce((size, [start, stop]) => size + stop - start, 0);

/**
 * Every pattern, one after another on the masked text, as the engine does. With spans, also where each mask stands
 * in the original text (each character of the result is mapped back to its original position).
 */
function scan(text: string, spans?: Span[]): { text: string; count: number } {
  let result = text;
  let count = 0;
  if (!spans) {
    for (const pattern of PATTERNS) {
      result = result.replace(pattern, () => {
        count += 1;
        return MASK;
      });
    }
    return { text: result, count };
  }
  let positions = Array.from({ length: text.length }, (_, index) => index);
  for (const pattern of PATTERNS) {
    const parts: string[] = [];
    const mapped: number[] = [];
    let end = 0;
    pattern.lastIndex = 0;
    for (let match = pattern.exec(result); match; match = pattern.exec(result)) {
      const start = match.index;
      const stop = start + match[0].length;
      parts.push(result.slice(end, start), MASK);
      for (let index = end; index < start; index += 1) mapped.push(positions[index]);
      for (let index = 0; index < MASK.length; index += 1) mapped.push(positions[start]);
      spans.push([positions[start], positions[stop - 1] + 1]);
      end = stop;
      count += 1;
    }
    if (!parts.length) continue;
    parts.push(result.slice(end));
    for (let index = end; index < result.length; index += 1) mapped.push(positions[index]);
    result = parts.join('');
    positions = mapped;
  }
  return { text: result, count };
}

/** The text with every known secret shape replaced by `[REDACTED]`, and how many were. */
export function redact(text: string): { text: string; count: number } {
  const early = [...providerSpans(text), ...labelledValues(text)];
  if (!early.length) return scan(text);
  const spans: Span[] = [];
  const sequential = scan(text, spans);
  const merged = merge([...spans, ...early]);
  if (covered(merged) === covered(merge(spans))) return sequential;
  let joined = '';
  let end = 0;
  for (const [start, stop] of merged) {
    joined += text.slice(end, start) + MASK;
    end = stop;
  }
  return { text: joined + text.slice(end), count: merged.length };
}
