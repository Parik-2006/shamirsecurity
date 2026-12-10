import React from 'react';

// ShamirSecurity brand assets (generated from the original LOGO.png, never redrawn):
//   /brand/logo-480.webp, /brand/logo-960.webp : full lockup, original 3:2 proportions
//   /brand/emblem-{64,128,256}.webp            : the central "S" emblem only (square crop)

export const BRAND_NAME = 'ShamirSecurity';

/** Full logo with wordmark. `width` is the rendered CSS width in px (height keeps 3:2). */
export function BrandLogo({ width = 360, priority = false, className, style }) {
  return (
    <img
      src="/brand/logo-480.webp"
      srcSet="/brand/logo-480.webp 480w, /brand/logo-960.webp 960w"
      sizes={`(max-width: 480px) 82vw, ${width}px`}
      width={width}
      height={Math.round((width * 2) / 3)}
      alt={`${BRAND_NAME}: secure, share, recover`}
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
export function BrandMark({ size = 32, style, alt = '' }) {
  return (
    <img
      src={size <= 32 ? '/brand/emblem-64.webp' : '/brand/emblem-128.webp'}
      srcSet="/brand/emblem-64.webp 64w, /brand/emblem-128.webp 128w, /brand/emblem-256.webp 256w"
      sizes={`${size}px`}
      width={size}
      height={size}
      alt={alt}
      aria-hidden={alt ? undefined : true}
      decoding="async"
      style={{ display: 'block', width: size, height: size, borderRadius: Math.round(size * 0.22), flexShrink: 0, ...style }}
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
