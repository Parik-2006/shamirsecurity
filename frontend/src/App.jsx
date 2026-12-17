import React, { useState, useEffect, useRef } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { CONTACT_EMAIL } from './pages/legal/LegalLayout';
import { BrandMark } from './components/Brand';
import AuthLayout from './components/AuthLayout';
import Tutorial from './components/Tutorial';
import VaultPage from './VaultPage';
import RegistrationVaultPage from './RegistrationVaultPage';
import Documentation from './pages/documentation';
import About from './pages/about';
import Verification from './pages/verification';
import TOTPSetup from './pages/TOTPSetup';
import StepUpReturn from './flows/StepUpReturn';

// New Modular Flows
import CreateVaultFlow from './flows/CreateVaultFlow';
import NormalUnlockFlow from './flows/NormalUnlockFlow';
import RecoveryUnlockFlow from './flows/RecoveryUnlockFlow';

import './App.css';
import { motion, AnimatePresence } from 'framer-motion';

import { apiPost } from './config';
import { setVaultSession, getVaultSession, clearVaultSession, newNonce, savePending } from './session';

if (typeof window !== 'undefined') {
  window.addEventListener('error', function (e) {
    if (e.message && e.message.includes('WebGLRenderer: Context Lost')) {
      alert('Graphics context lost. Please refresh the page.');
    }
  });
}

/* ════════════════════════════════════════════════════════════════
   LOGIN PAGE BACKGROUND — MULTI-LAYER CANVAS
   6 simultaneous visual systems:
   1. Particle field  — drifting gold/cyan nodes with connection lines
   2. Matrix rain     — falling columns of crypto characters
   3. Radar sweep     — rotating scan from off-center
   4. Orbital rings   — 4 concentric rings rotating at different speeds
   5. Circuit traces  — L-shaped PCB paths with traveling signal dots
   6. Pulse bursts    — expanding rings that bloom and fade
   All mouse-reactive: nodes are repelled by cursor position
   ════════════════════════════════════════════════════════════════ */
function LoginBackground() {
  const canvasRef = useRef(null);
  const mouseRef = useRef({ x: -9999, y: -9999 });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    let animId, w, h, frame = 0;

    const resize = () => {
      w = canvas.width = window.innerWidth;
      h = canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener('resize', resize);

    const onMove = e => {
      mouseRef.current = { x: e.clientX, y: e.clientY };
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('touchmove', e => {
      if (e.touches[0]) mouseRef.current = { x: e.touches[0].clientX, y: e.touches[0].clientY };
    }, { passive: true });

    /* ── 1. PARTICLE FIELD ── */
    const PARTICLE_COUNT = 55;
    const particles = Array.from({ length: PARTICLE_COUNT }, () => ({
      x: Math.random() * window.innerWidth,
      y: Math.random() * window.innerHeight,
      vx: (Math.random() - 0.5) * 0.35,
      vy: (Math.random() - 0.5) * 0.35,
      r: Math.random() * 2 + 0.8,
      cyan: Math.random() < 0.3,
    }));

    /* ── 2. MATRIX RAIN ── */
    const RAIN_CHARS = 'ABCDEF0123456789アイウエオカキクケコ░▒▓SHA';
    const COL_W = 18;
    const colCount = Math.ceil(window.innerWidth / COL_W);
    const rainCols = Array.from({ length: colCount }, () => ({
      y: Math.random() * -window.innerHeight,
      speed: Math.random() * 0.9 + 0.3,
      len: Math.floor(Math.random() * 14) + 4,
      active: Math.random() < 0.22,
      dormant: Math.floor(Math.random() * 500) + 80,
      chars: Array.from({ length: 18 }, () => RAIN_CHARS[Math.floor(Math.random() * RAIN_CHARS.length)]),
      mutT: 0,
      mutRate: Math.floor(Math.random() * 8) + 4,
      cyan: Math.random() < 0.25,
      size: Math.random() < 0.12 ? 11 : 9,
    }));

    /* ── 3. RADAR SWEEP ── */
    let radarAngle = 0;
    // Radar origin — offset from center so it doesn't sit behind the form
    const radarOX = () => w * 0.72;
    const radarOY = () => h * 0.5;
    const RADAR_R = () => Math.min(w, h) * 0.38;

    /* ── 4. CIRCUIT TRACES ── */
    const buildTraces = () => Array.from({ length: Math.max(6, Math.floor(w / 180)) }, () => {
      const x1 = Math.random() * w;
      const y1 = Math.random() * h;
      const x2 = x1 + (Math.random() - 0.5) * 360;
      const y2 = y1 + (Math.random() - 0.5) * 260;
      const cx = Math.random() < 0.5 ? x2 : x1;
      const cy = Math.random() < 0.5 ? y1 : y2;
      return {
        pts: [[x1, y1], [cx, cy], [x2, y2]],
        alpha: Math.random() * 0.07 + 0.025,
        cyan: Math.random() < 0.4,
        dot: { t: Math.random(), speed: Math.random() * 0.004 + 0.0015 },
      };
    });
    let traces = buildTraces();
    const lerp = (a, b, t) => a + (b - a) * t;

    /* ── 5. PULSE BURSTS ── */
    const pulses = [];
    let pulseTimer = 0;

    /* ── 6. ORBITING RINGS (drawn on canvas) ── */
    // Four rings at different radii, rotating at different speeds
    const orbits = [
      { r: () => Math.min(w, h) * 0.44, speed: 0.0008, dash: [18, 8], alpha: 0.055, cyan: false },
      { r: () => Math.min(w, h) * 0.34, speed: -0.0013, dash: [8, 14], alpha: 0.06, cyan: true },
      { r: () => Math.min(w, h) * 0.24, speed: 0.002, dash: [4, 20], alpha: 0.07, cyan: false },
      { r: () => Math.min(w, h) * 0.15, speed: -0.003, dash: [12, 6], alpha: 0.08, cyan: true },
    ];
    const orbitAngles = orbits.map(() => Math.random() * Math.PI * 2);

    /* ── DRAW LOOP ── */
    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      frame++;
      const mx = mouseRef.current.x;
      const my = mouseRef.current.y;

      /* ── Background radial gradient ── */
      const bgGrad = ctx.createRadialGradient(w * 0.5, h * 0.5, 0, w * 0.5, h * 0.5, Math.max(w, h) * 0.7);
      bgGrad.addColorStop(0, 'rgba(255,215,80,0.025)');
      bgGrad.addColorStop(0.5, 'rgba(0,0,0,0)');
      bgGrad.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, w, h);

      /* ── 1a. Dot grid ── */
      ctx.fillStyle = 'rgba(255,215,80,0.04)';
      for (let x = 0; x < w; x += 38)
        for (let y = 0; y < h; y += 38) {
          ctx.beginPath(); ctx.arc(x, y, 0.65, 0, Math.PI * 2); ctx.fill();
        }

      /* ── 6. Orbiting rings (behind everything) ── */
      const oCX = w * 0.5, oCY = h * 0.5;
      orbits.forEach((orb, i) => {
        orbitAngles[i] += orb.speed;
        const r = orb.r();
        const color = orb.cyan ? `rgba(90,210,190,${orb.alpha})` : `rgba(255,215,80,${orb.alpha})`;
        ctx.save();
        ctx.translate(oCX, oCY);
        ctx.rotate(orbitAngles[i]);
        ctx.setLineDash(orb.dash);
        ctx.beginPath();
        ctx.arc(0, 0, r, 0, Math.PI * 2);
        ctx.strokeStyle = color;
        ctx.lineWidth = orb.cyan ? 0.7 : 0.9;
        ctx.stroke();
        ctx.setLineDash([]);
        // Tick marks at 12 positions on each ring
        for (let t = 0; t < 12; t++) {
          const ang = (t / 12) * Math.PI * 2;
          const t0 = (t % 3 === 0) ? 5 : 2;
          ctx.beginPath();
          ctx.moveTo(Math.cos(ang) * (r - t0), Math.sin(ang) * (r - t0));
          ctx.lineTo(Math.cos(ang) * (r + t0), Math.sin(ang) * (r + t0));
          ctx.strokeStyle = color;
          ctx.lineWidth = (t % 3 === 0) ? 1 : 0.5;
          ctx.stroke();
        }
        ctx.restore();
      });

      /* ── 5. Circuit traces ── */
      traces.forEach(tr => {
        const [[x1, y1], [cx, cy], [x2, y2]] = tr.pts;
        const col = tr.cyan ? `rgba(90,210,190,${tr.alpha})` : `rgba(255,215,80,${tr.alpha})`;
        ctx.strokeStyle = col; ctx.lineWidth = 0.65;
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(cx, cy); ctx.lineTo(x2, y2); ctx.stroke();
        [[x1, y1], [cx, cy], [x2, y2]].forEach(([px, py]) => {
          ctx.beginPath(); ctx.arc(px, py, 1.8, 0, Math.PI * 2); ctx.fillStyle = col; ctx.fill();
        });
        tr.dot.t = (tr.dot.t + tr.dot.speed) % 1;
        const t = tr.dot.t;
        const px = t < 0.5 ? lerp(x1, cx, t * 2) : lerp(cx, x2, (t - 0.5) * 2);
        const py = t < 0.5 ? lerp(y1, cy, t * 2) : lerp(cy, y2, (t - 0.5) * 2);
        ctx.beginPath(); ctx.arc(px, py, 2.2, 0, Math.PI * 2);
        ctx.fillStyle = tr.cyan ? 'rgba(90,210,190,0.75)' : 'rgba(255,215,80,0.7)'; ctx.fill();
      });

      /* ── 2. Matrix rain ── */
      rainCols.forEach((col, ci) => {
        if (!col.active) { col.dormant--; if (col.dormant <= 0) { col.active = true; col.y = -col.len * COL_W; } return; }
        col.mutT++;
        if (col.mutT >= col.mutRate) {
          col.chars[Math.floor(Math.random() * col.chars.length)] = RAIN_CHARS[Math.floor(Math.random() * RAIN_CHARS.length)];
          col.mutT = 0;
        }
        ctx.font = `${col.size}px "JetBrains Mono", monospace`;
        for (let i = 0; i < col.len; i++) {
          const py = col.y - i * COL_W;
          if (py < -20 || py > h + 20) continue;
          const frac = i / col.len;
          const a = i === 0 ? 0.55 : (1 - frac) * 0.12 + 0.015;
          ctx.fillStyle = col.cyan
            ? (i === 0 ? `rgba(130,240,220,${a})` : `rgba(90,210,190,${a})`)
            : (i === 0 ? `rgba(255,235,120,${a})` : `rgba(255,215,80,${a})`);
          ctx.fillText(col.chars[i % col.chars.length], ci * COL_W + 3, py);
        }
        col.y += col.speed;
        if (col.y > h + col.len * COL_W) {
          col.y = 0; col.active = Math.random() < 0.38;
          col.dormant = Math.floor(Math.random() * 420) + 60;
          col.speed = Math.random() * 0.9 + 0.3;
          col.len = Math.floor(Math.random() * 14) + 4;
        }
      });

      /* ── 1b. Particle connections ── */
      for (let i = 0; i < particles.length; i++) {
        for (let j = i + 1; j < particles.length; j++) {
          const dx = particles[i].x - particles[j].x, dy = particles[i].y - particles[j].y;
          const d = Math.sqrt(dx * dx + dy * dy);
          if (d < 140) {
            ctx.strokeStyle = `rgba(255,215,80,${(1 - d / 140) * 0.1})`;
            ctx.lineWidth = 0.5;
            ctx.beginPath(); ctx.moveTo(particles[i].x, particles[i].y); ctx.lineTo(particles[j].x, particles[j].y); ctx.stroke();
          }
        }
      }

      /* ── 1c. Particles ── */
      particles.forEach(p => {
        // Mouse repulsion
        const dx = p.x - mx, dy = p.y - my;
        const d = Math.sqrt(dx * dx + dy * dy);
        if (d < 100) {
          const force = (100 - d) / 100 * 0.4;
          p.vx += (dx / d) * force;
          p.vy += (dy / d) * force;
        }
        // Speed cap + friction
        const spd = Math.sqrt(p.vx * p.vx + p.vy * p.vy);
        if (spd > 1.8) { p.vx *= 1.8 / spd; p.vy *= 1.8 / spd; }
        p.vx *= 0.995; p.vy *= 0.995;
        p.x += p.vx; p.y += p.vy;
        if (p.x < 0) p.x = w; if (p.x > w) p.x = 0;
        if (p.y < 0) p.y = h; if (p.y > h) p.y = 0;

        // Draw node
        const glow = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 4);
        glow.addColorStop(0, p.cyan ? 'rgba(90,210,190,0.35)' : 'rgba(255,215,80,0.35)');
        glow.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r * 4, 0, Math.PI * 2); ctx.fillStyle = glow; ctx.fill();
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = p.cyan ? 'rgba(90,210,190,0.8)' : 'rgba(255,215,80,0.75)'; ctx.fill();
      });

      /* ── 4. Pulse bursts ── */
      pulseTimer++;
      if (pulseTimer % 100 === 0) {
        // Spawn from a random particle
        const p = particles[Math.floor(Math.random() * particles.length)];
        pulses.push({ x: p.x, y: p.y, r: 0, maxR: 100, alpha: 0.4, cyan: p.cyan });
      }
      for (let i = pulses.length - 1; i >= 0; i--) {
        const p = pulses[i];
        p.r += 1.3; p.alpha = 0.4 * (1 - p.r / p.maxR);
        // Double ring per burst
        [0, 8].forEach(offset => {
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r + offset, 0, Math.PI * 2);
          ctx.strokeStyle = p.cyan ? `rgba(90,210,190,${p.alpha * (offset ? 0.35 : 1)})` : `rgba(255,215,80,${p.alpha * (offset ? 0.35 : 1)})`;
          ctx.lineWidth = offset ? 0.4 : 0.9;
          ctx.stroke();
        });
        if (p.r >= p.maxR) pulses.splice(i, 1);
      }

      /* ── 3. Radar sweep ── */
      radarAngle = (radarAngle + 0.012) % (Math.PI * 2);
      const rox = radarOX(), roy = radarOY(), rr = RADAR_R();
      const sweepLen = rr * 1.4;

      // Sweep fan
      for (let da = 0; da < Math.PI / 6; da += 0.018) {
        const ang = radarAngle - da;
        const alpha = (1 - da / (Math.PI / 6)) * 0.055;
        ctx.beginPath();
        ctx.moveTo(rox, roy);
        ctx.lineTo(rox + Math.cos(ang) * sweepLen, roy + Math.sin(ang) * sweepLen);
        ctx.strokeStyle = `rgba(255,215,80,${alpha})`;
        ctx.lineWidth = 2.5; ctx.stroke();
      }
      // Leading edge line
      ctx.beginPath();
      ctx.moveTo(rox, roy);
      ctx.lineTo(rox + Math.cos(radarAngle) * sweepLen, roy + Math.sin(radarAngle) * sweepLen);
      ctx.strokeStyle = 'rgba(255,215,80,0.2)'; ctx.lineWidth = 1.2; ctx.stroke();

      // Radar rings
      [1.0, 0.66, 0.33].forEach((frac, i) => {
        ctx.beginPath();
        ctx.arc(rox, roy, rr * frac, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(255,215,80,${0.04 + i * 0.01})`;
        ctx.lineWidth = 0.6; ctx.stroke();
      });

      // Cross-hairs
      ctx.strokeStyle = 'rgba(255,215,80,0.06)'; ctx.lineWidth = 0.5;
      ctx.beginPath(); ctx.moveTo(rox - rr, roy); ctx.lineTo(rox + rr, roy); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(rox, roy - rr); ctx.lineTo(rox, roy + rr); ctx.stroke();

      // Radar blips — small lit dots that decay
      if (frame % 90 === 0) {
        const ba = Math.random() * Math.PI * 2;
        const br = Math.random() * rr;
        pulses.push({
          x: rox + Math.cos(ba) * br, y: roy + Math.sin(ba) * br,
          r: 0, maxR: 22, alpha: 0.6, cyan: false
        });
      }

      // Radar origin dot
      ctx.beginPath(); ctx.arc(rox, roy, 3.5, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(255,215,80,0.55)'; ctx.fill();
      ctx.beginPath(); ctx.arc(rox, roy, 8, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(255,215,80,0.07)'; ctx.fill();

      /* Rebuild traces occasionally */
      if (frame % 2400 === 0) traces = buildTraces();

      animId = requestAnimationFrame(draw);
    };

    draw();

    return () => {
      cancelAnimationFrame(animId);
      window.removeEventListener('resize', resize);
      window.removeEventListener('mousemove', onMove);
    };
  }, []);

  return (
    <canvas ref={canvasRef} style={{
      position: 'fixed', inset: 0,
      width: '100%', height: '100%',
      pointerEvents: 'none', zIndex: 0,
    }} />
  );
}

/* ── Ambient CSS glow layers (pure DOM — no canvas) ────────────── */
function AmbientGlow() {
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 1, pointerEvents: 'none', overflow: 'hidden' }}>
      {/* Top-left gold bloom */}
      <motion.div
        animate={{ opacity: [0.5, 0.8, 0.5], scale: [1, 1.08, 1] }}
        transition={{ duration: 8, repeat: Infinity, ease: 'easeInOut' }}
        style={{
          position: 'absolute', top: '-10%', left: '-8%',
          width: '50vw', height: '50vw',
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(255,215,80,0.055) 0%, transparent 65%)',
        }}
      />
      {/* Bottom-right cyan bloom */}
      <motion.div
        animate={{ opacity: [0.4, 0.7, 0.4], scale: [1, 1.06, 1] }}
        transition={{ duration: 10, repeat: Infinity, ease: 'easeInOut', delay: 3 }}
        style={{
          position: 'absolute', bottom: '-12%', right: '-10%',
          width: '55vw', height: '55vw',
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(90,210,190,0.04) 0%, transparent 65%)',
        }}
      />
      {/* Center subtle pulse behind the form */}
      <motion.div
        animate={{ opacity: [0.2, 0.45, 0.2], scale: [0.95, 1.05, 0.95] }}
        transition={{ duration: 5, repeat: Infinity, ease: 'easeInOut', delay: 1 }}
        style={{
          position: 'absolute', top: '50%', left: '50%',
          transform: 'translate(-50%,-50%)',
          width: 'min(640px,80vw)', height: 'min(640px,80vw)',
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(255,215,80,0.03) 0%, transparent 70%)',
        }}
      />
    </div>
  );
}

/* ── Floating crypto tags ──────────────────────────────────────── */
function CryptoTags() {
  // Only what the app really uses: Fernet (AES-128-CBC + HMAC-SHA256) for entries and the
  // local share, PBKDF2-SHA256 and HKDF-SHA256 for key derivation, Shamir 2-of-3, and HTTPS (TLS).
  const tags = [
    // Kept in the outer margins so they never sit behind the two content columns.
    { text: 'Shamir 2-of-3', left: '1.5%', y: '16%', delay: 0, cyan: false },
    { text: 'HMAC-SHA256', right: '1.5%', y: '16%', delay: 0.5, cyan: true },
    { text: 'PBKDF2-SHA256', left: '1.5%', y: '42%', delay: 2.5, cyan: false },
    { text: 'TLS', right: '1.5%', y: '42%', delay: 2.0, cyan: true },
    { text: 'Fernet · AES-128', left: '1.5%', y: '68%', delay: 1.0, cyan: true },
    { text: 'HKDF-SHA256', right: '1.5%', y: '68%', delay: 1.5, cyan: false },
  ];

  return (
    <>
      {tags.map((tag, i) => (
        <motion.div
          key={i}
          className="sv-crypto-tag"
          initial={{ opacity: 0, scale: 0.85 }}
          animate={{ opacity: [0, 0.55, 0.35, 0.55], y: [0, -5, 0], scale: 1 }}
          transition={{
            opacity: { duration: 4, repeat: Infinity, delay: tag.delay, ease: 'easeInOut' },
            y: { duration: 4 + i * 0.3, repeat: Infinity, delay: tag.delay, ease: 'easeInOut' },
            scale: { duration: 0.5, delay: tag.delay },
          }}
          style={{
            position: 'fixed', left: tag.left, right: tag.right, top: tag.y, zIndex: 2,
            pointerEvents: 'none',
            display: 'flex', alignItems: 'center', gap: 5,
            padding: '4px 9px',
            background: 'rgba(8,11,14,0.75)',
            border: `1px solid ${tag.cyan ? 'rgba(90,210,190,0.22)' : 'rgba(255,215,80,0.18)'}`,
            borderRadius: 6,
            backdropFilter: 'blur(8px)',
          }}
        >
          <div style={{
            width: 4, height: 4, borderRadius: '50%', flexShrink: 0,
            background: tag.cyan ? 'rgba(90,210,190,0.85)' : 'rgba(255,215,80,0.85)',
            boxShadow: tag.cyan ? '0 0 5px rgba(90,210,190,0.7)' : '0 0 5px rgba(255,215,80,0.7)',
          }} />
          <span style={{
            fontFamily: '"JetBrains Mono", monospace',
            fontSize: '0.6rem', letterSpacing: '0.07em',
            color: tag.cyan ? 'rgba(90,210,190,0.85)' : 'rgba(255,215,80,0.8)',
          }}>
            {tag.text}
          </span>
        </motion.div>
      ))}
    </>
  );
}

/* ── Vertical scanning lines ───────────────────────────────────── */
function ScanLines() {
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 1, pointerEvents: 'none', overflow: 'hidden' }}>
      {/* Horizontal scan sweep */}
      <motion.div
        animate={{ y: ['-5%', '105%'] }}
        transition={{ duration: 8, repeat: Infinity, ease: 'linear', repeatDelay: 2 }}
        style={{
          position: 'absolute', left: 0, right: 0,
          height: 2,
          background: 'linear-gradient(90deg, transparent 0%, rgba(255,215,80,0.08) 20%, rgba(255,215,80,0.18) 50%, rgba(255,215,80,0.08) 80%, transparent 100%)',
          boxShadow: '0 0 12px rgba(255,215,80,0.15)',
        }}
      />
      {/* Vertical scan — right side */}
      <motion.div
        animate={{ x: ['105%', '-5%'] }}
        transition={{ duration: 12, repeat: Infinity, ease: 'linear', delay: 3, repeatDelay: 4 }}
        style={{
          position: 'absolute', top: 0, bottom: 0,
          width: 1,
          background: 'linear-gradient(180deg, transparent 0%, rgba(90,210,190,0.12) 30%, rgba(90,210,190,0.25) 50%, rgba(90,210,190,0.12) 70%, transparent 100%)',
          boxShadow: '0 0 10px rgba(90,210,190,0.12)',
        }}
      />
    </div>
  );
}

/* ── Top-Right Nav ─────────────────────────────────────────────── */
function TopNav({ onNavigate }) {
  return (
    <motion.nav
      className="sv-topnav"
      initial={{ opacity: 0, y: -12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: 0.1, duration: 0.4 }}
      style={{ position: 'fixed', top: 18, right: 22, display: 'flex', gap: 8, zIndex: 20 }}
    >
      {['Documentation', 'Verification', 'Setup MFA', 'About'].map((label, i) => (
        <motion.button
          key={label}
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.15 + i * 0.07 }}
          onClick={() => {
            const target = label.toLowerCase().replace(' ', '-');
            onNavigate && onNavigate(target);
          }}
          data-tutorial={`home-nav-${label.toLowerCase().replace(' ', '-')}`}
          style={{
            background: 'rgba(13,15,18,0.82)',
            border: '1px solid rgba(255,215,80,0.18)',
            color: 'rgba(255,215,80,0.7)',
            fontFamily: 'var(--font-display)',
            fontSize: '0.78rem',
            fontWeight: 600,
            letterSpacing: '0.04em',
            padding: '8px 16px',
            borderRadius: 8,
            cursor: 'pointer',
            backdropFilter: 'blur(12px)',
            transition: 'all 0.18s ease',
            whiteSpace: 'nowrap',
          }}
          onMouseEnter={e => {
            e.currentTarget.style.borderColor = 'rgba(255,215,80,0.45)';
            e.currentTarget.style.color = 'rgba(255,215,80,1)';
            e.currentTarget.style.background = 'rgba(255,215,80,0.09)';
          }}
          onMouseLeave={e => {
            e.currentTarget.style.borderColor = 'rgba(255,215,80,0.18)';
            e.currentTarget.style.color = 'rgba(255,215,80,0.7)';
            e.currentTarget.style.background = 'rgba(13,15,18,0.82)';
          }}
        >
          {label}
        </motion.button>
      ))}
    </motion.nav>
  );
}

/* ── Homepage copy (accurate to the implementation) ───────────── */
const HOME_LEAD = 'A password vault whose master key is split into three shares: one in your Google Drive, '
  + 'one on our server and one encrypted file you keep. Any two unlock your vault.';
const HOME_POINTS = [
  { icon: 'shares', title: 'Shamir 2-of-3 Secret Sharing', text: 'The vault key is split into three shares. Any two rebuild it; one alone reveals nothing.' },
  { icon: 'lock', title: 'Encrypted password storage', text: 'Every saved password is encrypted at rest with a key built from your shares.' },
  { icon: 'recover', title: 'Secure account recovery', text: 'Lost your file? Google sign-in plus your authenticator code issue a new one.' },
];

/* ── Site footer: what Google access is for + legal links ───── */
function SiteFooter() {
  return (
    <footer className="site-footer">
      <p>
        Shamir Vault uses Google sign-in to confirm your identity and saves one key share as a single file in
        your Google Drive. It can only see files it created.
      </p>
      <nav aria-label="Legal">
        <Link to="/privacy">Privacy Policy</Link>
        <Link to="/terms">Terms of Service</Link>
        <a href={`mailto:${CONTACT_EMAIL}`}>Contact</a>
      </nav>
    </footer>
  );
}

/* ── Auth Success Page ─────────────────────────────────────────── */
const OAUTH_ERRORS = {
  GOOGLE_DENIED: 'Google sign-in was cancelled.',
  MISSING_STATE: 'The sign-in response was incomplete. Please try again.',
  REGISTRATION_NOT_FOUND: 'Registration not found. Please start again.',
  REGISTRATION_ALREADY_USED: 'This registration link was already used.',
  REGISTRATION_EXPIRED: 'Registration expired. Please start again.',
  USERNAME_TAKEN: 'That username is not available.',
  OAUTH_NO_IDENTITY: 'Google did not confirm your identity. Please try again.',
  REGISTRATION_FAILED: 'Registration failed. Please try again.',
  OAUTH_CLIENT_INVALID: "Google sign-in isn't available for this app right now, so nothing was saved. Please try again later or contact support.",
  DRIVE_API_DISABLED: "Google Drive isn't available for this app right now, so nothing was saved. Please try again later or contact support.",
  DRIVE_PERMISSION_MISSING: "Google Drive access wasn't granted. Start again and tick the Google Drive permission on Google's screen.",
  DRIVE_QUOTA_EXCEEDED: "Your Google Drive is full. Free up some space and start again.",
  DRIVE_UNAVAILABLE: "Google Drive didn't respond. Please start again in a moment.",
};
export function AuthSuccessPage() {
  const params = new URLSearchParams(window.location.search);
  const error = params.get('error');
  const regComplete = params.get('reg_complete');
  const message = error
    ? (OAUTH_ERRORS[error] || 'Registration failed. Please try again.')
    : regComplete ? 'Registration complete! You may now download your share.' : '';
  return (
    <div className="sv-page sv-status-page">
      <motion.div
        initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45 }}
        className="sv-card"
        style={{ maxWidth: 480, width: '100%', padding: '48px 40px', textAlign: 'center' }}
      >
        <div style={{ marginBottom: 24 }}>
          <BrandMark size={56} style={{ margin: '0 auto', opacity: error ? 0.75 : 1 }} />
        </div>
        <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.6rem', marginBottom: 12 }}>
          Registration Status
        </h2>
        <p style={{ color: error ? 'var(--red)' : 'var(--gold)', marginBottom: 28, fontSize: '0.9rem' }}>
          {message}
        </p>
        <button className="sv-btn sv-btn-primary" onClick={() => window.location.href = '/'}>
          Go to Home
        </button>
      </motion.div>
    </div>
  );
}

/* ── Main App ──────────────────────────────────────────────────── */
function App() {
  const location = useLocation();

  // ── RECOVERY URL LISTENER ──
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const isRecoveryReturn = params.get('recovery_totp') === '1';
    const isRecoveryError = !!params.get('recovery_error');

    if (isRecoveryReturn || isRecoveryError) {
      // Clear any stale vault state so we don't accidentally show VaultPage
      setVaultPage(false);
      setCredentialsReady(false);
      setPage('recovery-unlock');
      return;
    }
    // Back from a Google step-up (authenticator enrolment or key rotation)
    const stepup = params.get('stepup');
    if (stepup === 'totp' && params.get('stepup_id')) {
      setVaultPage(false);
      setStepupId(params.get('stepup_id'));
      setPage('setup-mfa');
    } else if (stepup === 'rotate' || params.get('stepup_error')) {
      setVaultPage(false);
      setStepupParams(params);
      setPage('stepup-return');
    }
  }, [location]);

  // ── ALL ORIGINAL LOGIC PRESERVED EXACTLY ──
  const [credentialsReady, setCredentialsReady] = useState(false);
  const navigate = useNavigate();
  const [page, setPage] = useState('login'); // login | register | setup-mfa | normal-unlock | recovery-unlock
  const [pendingSessionToken, setPendingSessionToken] = useState(null);
  const [mfaStartAtVerify, setMfaStartAtVerify] = useState(false);
  const [stepupId, setStepupId] = useState(null);
  const [stepupParams, setStepupParams] = useState(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [vaultPage, setVaultPage] = useState(false);

  useEffect(() => {
    if (location.pathname === '/vault' || location.pathname === '/download-share') {
      if (getVaultSession()) { setCredentialsReady(true); setVaultPage(true); } else { setCredentialsReady(false); }
    }
  }, [location]);

  useEffect(() => {
    function handleRegistrationComplete(event) {
      if (event.origin !== window.location.origin) return;   // only our own windows
      if (event.data && (event.data.type === 'registration-complete' || event.data.type === 'registration-finish')) {
        navigate(`/download-share?reg_complete=${encodeURIComponent(event.data.reg_complete)}`);
        try { window.sessionStorage.removeItem('registration_attempted'); } catch { /* storage unavailable */ }
      }
    }
    window.addEventListener('message', handleRegistrationComplete);
    return () => window.removeEventListener('message', handleRegistrationComplete);
  }, [navigate]);

  const handleCreateVault = async () => {
    setError(''); setSuccess(''); setLoading(true);
    try { window.sessionStorage.setItem('registration_attempted', '1'); } catch { /* storage unavailable */ }
    try {
      if (!username || !password) { setError('Please enter username and password.'); setLoading(false); return; }
      // Cold starts + Google/Supabase calls can take a while: allow 60 s.
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 60000);
      const nonce = newNonce();
      let data;
      try {
        data = await apiPost('/api/register/init', { username, password, nonce }, { signal: controller.signal });
      } catch (err) {
        if (err.name === 'AbortError') { setError('Vault creation timed out. Please try again.'); }
        else { setError('Network error. Please check your connection.'); }
        setLoading(false); return;
      } finally { clearTimeout(timeoutId); }
      if (data && data.auth_url && data.reg_id) {
        // Bind the OAuth round-trip to this tab: the result can only be collected with this nonce.
        savePending('registration', { reg_id: data.reg_id, nonce });
        setSuccess('Redirecting to Google sign-in…');
        window.location.href = data.auth_url; return;
      }
      setError('Vault creation failed: ' + ((data && data.message) || 'no response from server.'));
    } catch (err) { setError('Could not connect to the server. Error: ' + err.message); }
    finally { setLoading(false); }
  };

  // Called by the unlock / recovery flows with an encrypted vault token (never the key).
  const handleUnlockWithShare = (vaultToken, username, expiresIn) => {
    setVaultSession(username, vaultToken, expiresIn);
    setVaultPage(true); setCredentialsReady(true);
  };

  const handleNavigate = (target) => {
    // target arrives as lowercase: 'documentation', 'verification', 'about'
    setPage(target);
    if (target === 'about') {
      try { sessionStorage.setItem('about_seen', '1'); } catch { /* storage unavailable */ }
    }
  };

  // Route guards
  if (vaultPage && localStorage.getItem('justRegistered') === 'true') {
    setTimeout(() => localStorage.setItem('justRegistered', 'false'), 0);
    return <RegistrationVaultPage />;
  }
  if (vaultPage && credentialsReady && localStorage.getItem('justRegistered') !== 'true') {
    const vs = getVaultSession();
    return (
      <VaultPage username={vs?.username} vaultToken={vs?.token} onLogout={() => {
        setVaultPage(false); setPage('login');
        clearVaultSession();
      }} />
    );
  }

  /* ── Login Page UI ─────────────────────────────────────────── */
  return (
    <AnimatePresence mode="wait">

      {page === 'login' && (
        <motion.div
          key="login-centered"
          className="sv-login"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          transition={{ duration: 0.4 }}
          style={{ background: 'var(--bg-base)' }}
        >
          <LoginBackground />
          <AmbientGlow />
          <CryptoTags />
          <ScanLines />
          <TopNav onNavigate={handleNavigate} />
          <Tutorial
            id="homepage"
            title="ShamirSecurity overview"
            steps={[
              { title: 'A vault protected by shares', text: 'ShamirSecurity splits the vault key into three shares. Any two can rebuild it; no single share is enough.', target: '[data-tutorial="auth-explanation"]' },
              { title: 'Choose a username', text: 'Use 3–64 characters. Start with a letter or number; the remaining characters may include letters, numbers, dot, underscore, at sign or hyphen.', target: '[data-tutorial="home-username"]' },
              { title: 'Set a master password', text: 'Use 8–1024 characters. It encrypts the local share file and is required with that file during normal unlock.', target: '[data-tutorial="home-master-password"]' },
              { title: 'Create a vault', text: 'Vault creation uses Google sign-in and stores one share in your Drive. Nothing is submitted until you choose this button.', target: '[data-tutorial="home-create-vault"]' },
              { title: 'Why Google Drive access is requested', text: 'Google confirms the linked account, and Drive permission lets ShamirSecurity create and retrieve its own vault share file. The app needs that share for recovery.', target: '[data-tutorial="home-create-vault"]' },
              { title: 'Unlock an existing vault', text: 'Select this to verify your encrypted local share and then enter your current authenticator code.', target: '[data-tutorial="home-unlock-vault"]' },
              { title: 'Recover a missing local share', text: 'Recovery uses the linked Google account and a valid authenticator code to issue a replacement local share.', target: '[data-tutorial="home-recovery"]' },
              { title: 'Read the documentation', text: 'Find a plain-language overview of how the shares, storage and unlock steps work.', target: '[data-tutorial="home-nav-documentation"]' },
              { title: 'Review verification details', text: 'Open the verification page for technical security and implementation information.', target: '[data-tutorial="home-nav-verification"]' },
              { title: 'Set up MFA', text: 'Authenticator setup verifies your vault identity before it links an authenticator app.', target: '[data-tutorial="home-nav-setup-mfa"]' },
              { title: 'About ShamirSecurity', text: 'Learn about the project and use the legal links in the footer to review the Privacy Policy and Terms.', target: '[data-tutorial="home-nav-about"]' },
            ]}
          />

          <main className="sv-login-main">
            <AuthLayout priority heading="ShamirSecurity · Shamir Vault" lead={HOME_LEAD} points={HOME_POINTS}>
              <CreateVaultFlow
                username={username} setUsername={setUsername}
                password={password} setPassword={setPassword}
                loading={loading} error={error} success={success}
                onCreateVault={handleCreateVault}
                onUnlockLogin={() => setPage('normal-unlock')}
              />

              <motion.button
                whileHover={{ scale: 1.05, color: '#5ad2be' }}
                onClick={() => setPage('recovery-unlock')}
                className="sv-login-recovery"
                data-tutorial="home-recovery"
                style={{
                  background: 'none', border: 'none',
                  color: 'rgba(90,210,190,0.6)', cursor: 'pointer',
                  fontFamily: 'var(--font-display)', fontSize: '0.8rem',
                  fontWeight: 600, letterSpacing: '0.04em', textDecoration: 'underline',
                }}
              >
                Lost your local share? Try Recovery →
              </motion.button>
              <motion.div
                initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.55 }}
                style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 8 }}
              >
                <motion.div
                  animate={{ opacity: [1, 0.4, 1], boxShadow: ['0 0 6px rgba(74,222,128,0.6)', '0 0 12px rgba(74,222,128,0.9)', '0 0 6px rgba(74,222,128,0.6)'] }}
                  transition={{ duration: 2, repeat: Infinity, ease: 'easeInOut' }}
                  style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--green)', flexShrink: 0 }}
                />
                <span style={{ fontSize: '0.65rem', color: 'var(--text-muted)', letterSpacing: '0.1em', textTransform: 'uppercase' }}>
                  Encrypted at rest · Shamir (2-of-3)
                </span>
              </motion.div>
            </AuthLayout>
          </main>
          <SiteFooter />
        </motion.div>
      )}

      {page === 'normal-unlock' && (
        <motion.div key="normal-unlock" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.3 }}>
          <NormalUnlockFlow
            initialStep={mfaStartAtVerify ? 1 : 0}
            initialSessionToken={pendingSessionToken || ''}
            username={username} password={password}
            onUnlock={handleUnlockWithShare}
            onBack={() => setPage('login')}
            onGoToSetupMFA={(token) => {
              setPendingSessionToken(token);
              setMfaStartAtVerify(false);
              setPage('setup-mfa');
            }}
          />
        </motion.div>
      )}

      {page === 'recovery-unlock' && (
        <motion.div key="recovery-unlock" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.3 }}>
          <RecoveryUnlockFlow
            username={username}
            onUnlock={(vaultToken, user, expiresIn) => {
              handleUnlockWithShare(vaultToken, user, expiresIn);
            }}
            onBack={() => setPage('login')}
          />
        </motion.div>
      )}


      {/* ── Documentation page ── */}
      {page === 'documentation' && (
        <motion.div
          key="documentation"
          initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -16 }} transition={{ duration: 0.35 }}
        >
          <Documentation onBack={() => setPage('login')} />
        </motion.div>
      )}

      {/* ── Verification page ── */}
      {page === 'verification' && (
        <motion.div
          key="verification"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }}
          exit={{ opacity: 0 }} transition={{ duration: 0.3 }}
        >
          <Verification onBack={() => setPage('login')} />
        </motion.div>
      )}

      {/* ── About page ── */}
      {page === 'about' && (
        <motion.div
          key="about"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }}
          exit={{ opacity: 0 }} transition={{ duration: 0.3 }}
        >
          <About onClose={() => setPage('login')} />
        </motion.div>
      )}

      {/* ── Return from a Google step-up (key rotation / errors) ── */}
      {page === 'stepup-return' && stepupParams && (
        <motion.div key="stepup-return" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <StepUpReturn
            params={stepupParams}
            onHome={() => { setStepupParams(null); navigate('/'); setPage('login'); }}
            onOpenVault={() => { setStepupParams(null); setCredentialsReady(true); setVaultPage(true); }}
          />
        </motion.div>
      )}

      {/* ── TOTP Setup page ── */}
      {page === 'setup-mfa' && (
        <motion.div
          key="mfa-setup"
          initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 1.05 }} transition={{ duration: 0.3 }}
        >
          <TOTPSetup
            onBack={() => {
              setStepupId(null);
              if (pendingSessionToken) {
                setMfaStartAtVerify(true);
                setPage('normal-unlock');
              } else {
                setPendingSessionToken(null);
                setMfaStartAtVerify(false);
                setPage('login');
              }
            }}
            backLabel={pendingSessionToken ? 'Back to Unlock' : 'Back to Login'}
            sessionToken={pendingSessionToken}
            stepupId={stepupId}
            initialStep={mfaStartAtVerify ? 'verify' : null}
            onComplete={(data) => {
              const token = data?.vault_token;
              const user = data?.username || username;

              if (token && user) {
                setVaultSession(user, token, data?.expires_in);
                setVaultPage(true);
                setCredentialsReady(true);
                setPendingSessionToken(null);
              } else {
                // If it was just a setup (no key), we go back to login/home
                setPage('login');
                setPendingSessionToken(null);
              }
            }}
          />
        </motion.div>
      )}

    </AnimatePresence>
  );
}

export default App;
