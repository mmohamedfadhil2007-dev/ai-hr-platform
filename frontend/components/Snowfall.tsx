"use client";

import { useEffect, useRef } from "react";

type Flake = {
  x: number;
  y: number;
  r: number;
  speed: number;
  drift: number;
  phase: number;
  vx: number;
  vy: number;
  opacity: number;
};

export default function Snowfall({ active }: { active: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (!active) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let width = window.innerWidth;
    let height = window.innerHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    function resize() {
      width = window.innerWidth;
      height = window.innerHeight;
      if (!canvas || !ctx) return;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    resize();

    const count = reduceMotion ? 45 : Math.min(130, Math.max(70, Math.floor(width / 12)));
    const flakes: Flake[] = Array.from({ length: count }, () => ({
      x: Math.random() * width,
      y: Math.random() * height,
      r: 1.4 + Math.random() * 3.4,
      speed: (reduceMotion ? 0.35 : 0.65) + Math.random() * (reduceMotion ? 0.45 : 1.35),
      drift: (Math.random() - 0.5) * 0.45,
      phase: Math.random() * Math.PI * 2,
      vx: 0,
      vy: 0,
      opacity: 0.42 + Math.random() * 0.5,
    }));

    const mouse = { x: -9999, y: -9999, vx: 0, vy: 0, active: false };
    let lastX = -9999;
    let lastY = -9999;

    function onMove(e: PointerEvent) {
      if (lastX !== -9999) {
        mouse.vx = (e.clientX - lastX) * 0.18;
        mouse.vy = (e.clientY - lastY) * 0.18;
      }
      lastX = e.clientX;
      lastY = e.clientY;
      mouse.x = e.clientX;
      mouse.y = e.clientY;
      mouse.active = true;
    }

    function onLeave() {
      mouse.active = false;
      mouse.x = -9999;
      mouse.y = -9999;
      lastX = -9999;
      lastY = -9999;
    }

    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerleave", onLeave);

    let rafId = 0;
    let tick = 0;
    const radius = 120;

    function frame() {
      if (!ctx) return;
      tick += 0.014;
      ctx.clearRect(0, 0, width, height);

      for (let i = 0; i < flakes.length; i++) {
        const f = flakes[i];
        const sway = Math.sin(tick * (0.8 + f.r * 0.18) + f.phase) * 0.55;

        if (mouse.active) {
          const dx = f.x - mouse.x;
          const dy = f.y - mouse.y;
          const dist = Math.hypot(dx, dy);
          if (dist < radius && dist > 0.001) {
            const force = (1 - dist / radius) * 0.9;
            f.vx += (dx / dist) * force * 0.45 + mouse.vx * force * 0.06;
            f.vy += (dy / dist) * force * 0.45 + mouse.vy * force * 0.06;
          }
        }

        f.vx *= 0.96;
        f.vy *= 0.96;
        f.x += f.drift + sway + f.vx;
        f.y += f.speed + f.vy;

        if (f.y > height + 10) {
          f.y = -10;
          f.x = Math.random() * width;
          f.vx = 0;
          f.vy = 0;
        }
        if (f.x > width + 10) f.x = -10;
        else if (f.x < -10) f.x = width + 10;

        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        const grad = ctx.createRadialGradient(f.x, f.y, 0, f.x, f.y, f.r * 1.4);
        grad.addColorStop(0, `rgba(255, 255, 255, ${f.opacity})`);
        grad.addColorStop(0.6, `rgba(232, 236, 255, ${f.opacity * 0.72})`);
        grad.addColorStop(1, "rgba(210, 220, 255, 0)");
        ctx.fillStyle = grad;
        ctx.fill();
      }

      mouse.vx *= 0.85;
      mouse.vy *= 0.85;
      rafId = window.requestAnimationFrame(frame);
    }

    rafId = window.requestAnimationFrame(frame);

    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerleave", onLeave);
    };
  }, [active]);

  if (!active) return null;

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 9999,
        pointerEvents: "none",
      }}
    />
  );
}
