import React from 'react';

// ShamirSecurity brand assets (resized from the originals in the repo root, never redrawn):
//   /brand/logo-480.webp, /brand/logo-960.webp : LOGO.png, full logo, homepage only
//                                                (original 1312x1199 proportions, transparent)
//   /brand/emblem-{64,128,256}.webp            : LOGO2.png, symbol only, every other placement
//                                                (dark background made transparent, square)
const LOGO_RATIO = 1199 / 1312;   // height / width of LOGO.png

export const BRAND_NAME = 'ShamirSecurity';

/** Full logo with wordmark. `width` is the rendered CSS width in px (height keeps LOGO_RATIO). */
export function BrandLogo({ width = 360, priority = false, className, style }) {
  return (
    <img
      src="/brand/logo-480.webp"
      srcSet="/brand/logo-480.webp 480w, /brand/logo-960.webp 960w"
      sizes={`(max-width: 480px) 72vw, ${width}px`}
      width={width}
      height={Math.round(width * LOGO_RATIO)}
      alt={`${BRAND_NAME}: secure, share, recover. Secure multi-key secret management`}
      decoding="async"
      fetchPriority={priority ? 'high' : 'auto'}
      loading={priority ? 'eager' : 'lazy'}
      style={{ display: 'block', width: `min(${width}px, 82vw)`, height: 'auto', userSelect: 'none', ...style }}
      className={className}
      draggable={false}
    />
  );
}

/** Square emblem for navigation bars, cards and small placements. */
export function BrandMark({ size = 32, style, alt = '', className }) {
  return (
    <img
      src={size <= 32 ? '/brand/emblem-64.webp' : '/brand/emblem-128.webp'}
      srcSet="/brand/emblem-64.webp 64w, /brand/emblem-128.webp 128w, /brand/emblem-256.webp 256w"
      sizes={className ? '(max-width: 560px) 44px, 64px' : `${size}px`}
      width={size}
      height={size}
      alt={alt}
      aria-hidden={alt ? undefined : true}
      decoding="async"
      className={className}
      style={{ display: 'block', width: size, height: size, objectFit: 'contain', flexShrink: 0, ...style }}
      draggable={false}
    />
  );
}

/** Emblem + name, used as a home link at the top of flow pages and in nav bars. */
// Not a link by default: several flows hold one-time data in memory (a share to download,
// a rotation result), and an accidental click on the logo must not discard it.
export function BrandBadge({ size = 30, href = null, label = BRAND_NAME, center = false, style }) {
  const content = (
    <>
      <BrandMark size={size} />
      <span style={{
        fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: size >= 36 ? '1.1rem' : '0.95rem',
        letterSpacing: '0.04em', color: 'var(--gold)', whiteSpace: 'nowrap',
      }}>
        {label}
      </span>
    </>
  );
  const base = {
    display: 'inline-flex', alignItems: 'center', gap: 10, textDecoration: 'none',
    ...(center ? { margin: '0 auto' } : null), ...style,
  };
  return href
    ? <a href={href} style={base} aria-label={`${label} home`}>{content}</a>
    : <span style={base}>{content}</span>;
}

/** Centered brand row above a flow card (unlock, recovery, authenticator, share download). */
export function FlowBrand({ style }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 22, ...style }}>
      <BrandBadge size={34} />
    </div>
  );
}
