// Next.js stamps this nonce on its own inline scripts while rendering, so any
// script without it - an injected one - is refused. Every page must render per
// request for that to work; the root layout reads the session, so they do.
export function buildContentSecurityPolicy(nonce: string, isDevelopment: boolean): string {
  const directives = [
    "default-src 'self'",
    // React's debugging needs eval in development only.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDevelopment ? " 'unsafe-eval'" : ""}`,
    // The UI library renders style attributes; style injection is a far smaller risk than script injection.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' blob: data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ];
  // next dev serves plain HTTP.
  if (!isDevelopment) directives.push("upgrade-insecure-requests");
  return directives.join("; ");
}
