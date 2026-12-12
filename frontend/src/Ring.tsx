import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from "react";
import type { Tier } from "./api";
import { day } from "./format";
import { INNER, OUTER, inShadow, renderPlanet } from "./planet";

/** [review id, unix seconds, sentiment from -1 to 1, trust tier] */
export type RingPoint = [number, number, number, Tier];

const GAP = 0.2; // radians left open between the newest and the oldest review
const LIFT: Record<Tier, number> = { clear: 0, some: 0, strong: 0.34 };
const REACH = 16; // pixels within which the pointer finds a particle

type Colour = [number, number, number];
const NEGATIVE: Colour = [239, 93, 143];
const NEUTRAL: Colour = [139, 154, 181];
const POSITIVE: Colour = [76, 148, 234];
const GOLD = "#f2b632";

const mix = (a: Colour, b: Colour, t: number) => a.map((v, i) => Math.round(v + (b[i] - v) * t)).join(",");
const tint = (score: number) => (score < 0 ? mix(NEUTRAL, NEGATIVE, -score) : mix(NEUTRAL, POSITIVE, score));
/** A steady pseudo-random number from 0 to 1 for each review, so nothing jumps between frames. */
const noise = (n: number) => {
  const value = Math.sin(n * 12.9898) * 43758.5453;
  return value - Math.floor(value);
};
const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value));

interface View { turn: number; tilt: number }
interface Placed { x: number; y: number; depth: number; base: number; dark: boolean }

interface Props {
  points: RingPoint[];
  label: string;
  /** Shown on the planet. */
  value?: string;
  caption?: string;
  selected?: number | null;
  onSelect?: (id: number) => void;
  /** Turn slowly, for the home page, where the ring is not being read. */
  drift?: boolean;
  className?: string;
}

/**
 * A product's reviews as Saturn's rings. Each particle is one review: the angle
 * is its date, the distance from the planet is how positive the text is, and
 * strongly flagged reviews stand above the ring plane.
 */
export function Ring({ points, label, value, caption, selected, onSelect, drift, className = "" }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const view = useRef<View>({ turn: Math.PI / 2 + GAP / 2, tilt: 0.38 });
  const placed = useRef<Placed[]>([]);
  const redraw = useRef(() => {});
  const drag = useRef<{ x: number; y: number; from: View; moved: boolean } | null>(null);
  const [hover, setHover] = useState<number | null>(null);
  const hovered = useRef<number | null>(null);
  const chosen = useRef<number | null | undefined>(selected);
  hovered.current = hover;
  chosen.current = selected;

  const interactive = Boolean(onSelect);

  useEffect(() => {
    const element = canvas.current!;
    const context = element.getContext("2d")!;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const times = points.map((p) => p[1]);
    const first = Math.min(...times);
    const span = Math.max(...times) - first || 1;
    const sweep = 2 * Math.PI - (drift ? 0 : GAP);
    const shape = points.map(([id, time, score]) => ({
      angle: ((time - first) / span) * sweep,
      radius: INNER + ((score + 1) / 2) * (OUTER - INNER) + (noise(id) - 0.5) * 0.07,
      size: 0.75 + noise(id + 0.5) * 0.9,
      colour: tint(score),
      shade: 0.55 + noise(id + 0.25) * 0.45,
    }));
    placed.current = points.map(() => ({ x: 0, y: 0, depth: 0, base: 0, dark: false }));
    // A few hundred reviews need larger particles than a few thousand to read as a ring.
    const weight = clamp(Math.sqrt(3000 / points.length), 1, 1.8);
    let frame = 0;
    let begun = 0;
    let visible = true;
    let globe: { key: string; image: HTMLCanvasElement } | null = null;

    function draw(now: number) {
      frame = 0;
      begun ||= now;
      const intro = still ? 1 : Math.min((now - begun) / 1700, 1);
      if (drift && !still) view.current.turn += 0.0006;
      const { turn, tilt } = view.current;
      const ratio = devicePixelRatio || 1;
      const width = element.clientWidth;
      const height = element.clientHeight;
      if (element.width !== Math.round(width * ratio) || element.height !== Math.round(height * ratio)) {
        element.width = Math.round(width * ratio);
        element.height = Math.round(height * ratio);
      }
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.clearRect(0, 0, width, height);

      const flat = Math.sin(tilt);
      // Outside the rings there has to be room for the dates.
      const planet = Math.min((width - (interactive ? 112 : 0)) / (2 * OUTER + 0.45), height / (2 * Math.max(OUTER * flat, 1) + 0.9));
      const cx = width / 2;
      const cy = height / 2;
      const project = (angle: number, radius: number, lift = 0) => {
        const a = angle + turn;
        const depth = Math.sin(a) * radius;
        const scale = 1 + (depth / OUTER) * 0.1 * Math.cos(tilt);
        return {
          x: cx + Math.cos(a) * radius * planet * scale,
          y: cy + depth * flat * planet * scale - lift * Math.cos(tilt) * planet,
          base: cy + depth * flat * planet * scale,
          depth,
          dark: inShadow(Math.cos(a) * radius, depth, tilt),
        };
      };

      shape.forEach((particle, i) => {
        // On arrival, reviews stream outward from the planet, oldest first.
        const own = clamp(intro * 2 - particle.angle / (2 * Math.PI), 0, 1);
        const eased = 1 - (1 - own) ** 3;
        placed.current[i] = project(
          particle.angle - (1 - eased) * 0.9,
          1 + (particle.radius - 1) * eased,
          LIFT[points[i][3]] * eased,
        );
      });

      const particle = (i: number) => {
        const { x, y, depth, base, dark } = placed.current[i];
        const { size, colour, shade } = shape[i];
        const tier = points[i][3];
        const near = (0.75 + 0.25 * (depth / OUTER)) * (dark ? 0.55 : 1);
        if (tier === "clear") {
          const side = size * 2 * near * weight * clamp(planet / 130, 0.75, 1.25);
          context.fillStyle = `rgba(${colour},${shade * near})`;
          context.fillRect(x - side / 2, y - side / 2, side, side);
          return;
        }
        if (tier === "strong") {
          context.strokeStyle = "rgba(242,182,50,0.45)";
          context.lineWidth = 1;
          context.beginPath();
          context.moveTo(x, base);
          context.lineTo(x, y);
          context.stroke();
        }
        context.fillStyle = GOLD;
        context.globalAlpha = tier === "strong" ? 1 : 0.7 * near;
        context.beginPath();
        context.arc(x, y, (tier === "strong" ? 2.6 : 1.5) * near, 0, 7);
        context.fill();
        context.globalAlpha = 1;
      };

      const halves = [[], []] as number[][];
      placed.current.forEach(({ depth }, i) => halves[depth < 0 ? 0 : 1].push(i));
      // Flagged reviews are drawn last in each half so the crowd never hides them.
      const rank = { clear: 0, some: 1, strong: 2 };
      halves.forEach((half) => half.sort((a, b) => rank[points[a][3]] - rank[points[b][3]]));

      halves[0].forEach(particle);
      // While dragging, a coarser planet keeps the frame rate up.
      const size = Math.round(Math.min(planet * 2 * ratio, drag.current?.moved ? 240 : 900));
      const key = `${size} ${tilt.toFixed(3)}`;
      if (globe?.key !== key) globe = { key, image: renderPlanet(size, tilt) };
      context.drawImage(globe.image, cx - planet, cy - planet, planet * 2, planet * 2);
      if (value) drawValue(context, cx, cy, planet, value, caption);
      halves[1].forEach(particle);
      if (interactive && intro === 1) drawDates(context, project, first, span, cy);

      for (const [i, strong] of [[hovered.current, false], [points.findIndex((p) => p[0] === chosen.current), true]] as const) {
        if (i == null || i < 0 || !placed.current[i]) continue;
        context.strokeStyle = strong ? "#ffffff" : "rgba(255,255,255,0.8)";
        context.lineWidth = strong ? 2 : 1.5;
        context.beginPath();
        context.arc(placed.current[i].x, placed.current[i].y, strong ? 8 : 6, 0, 7);
        context.stroke();
      }
      if (visible && (intro < 1 || (drift && !still))) redraw.current();
    }

    redraw.current = () => { frame ||= requestAnimationFrame(draw); };
    const resize = new ResizeObserver(() => redraw.current());
    resize.observe(element);
    const sight = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) redraw.current();
    });
    sight.observe(element);
    document.fonts?.ready.then(() => redraw.current());
    return () => {
      cancelAnimationFrame(frame);
      redraw.current = () => {};
      resize.disconnect();
      sight.disconnect();
    };
  }, [points, value, caption, drift, interactive]);

  useEffect(() => redraw.current(), [hover, selected]);

  function nearest(event: PointerEvent) {
    const box = canvas.current!.getBoundingClientRect();
    const [px, py] = [event.clientX - box.left, event.clientY - box.top];
    let best: number | null = null;
    let closest = REACH ** 2;
    placed.current.forEach(({ x, y }, i) => {
      // A flagged review is the likelier target, so it wins a close call.
      const distance = ((x - px) ** 2 + (y - py) ** 2) * (points[i][3] === "strong" ? 0.4 : 1);
      if (distance < closest) [best, closest] = [i, distance];
    });
    return best;
  }

  function onMove(event: PointerEvent) {
    const held = drag.current;
    if (!held) return setHover(nearest(event));
    const [dx, dy] = [event.clientX - held.x, event.clientY - held.y];
    if (Math.hypot(dx, dy) > 4) held.moved = true;
    if (!held.moved) return;
    view.current = { turn: held.from.turn - dx * 0.006, tilt: clamp(held.from.tilt + dy * 0.005, 0.12, 1.5) };
    setHover(null);
    redraw.current();
  }

  function onUp(event: PointerEvent) {
    const held = drag.current;
    drag.current = null;
    if (held?.moved) redraw.current(); // sharpen the planet again
    if (!held || held.moved) return;
    const hit = nearest(event);
    if (hit != null) onSelect?.(points[hit][0]);
  }

  function onKey(event: KeyboardEvent) {
    const move = { ArrowLeft: 1, ArrowRight: -1 }[event.key]; // points are newest first
    if (move) {
      event.preventDefault();
      setHover((i) => clamp((i ?? (move > 0 ? -1 : points.length)) + move, 0, points.length - 1));
    } else if (event.key === "Enter" && hover != null) {
      onSelect?.(points[hover][0]);
    }
  }

  const tip = hover == null ? null : points[hover];
  const spot = hover == null ? null : placed.current[hover];
  return (
    <div className={`relative ${className}`}>
      <canvas
        ref={canvas}
        role="img"
        aria-label={label}
        tabIndex={interactive ? 0 : undefined}
        className={`block size-full ${interactive ? "touch-pan-y cursor-grab active:cursor-grabbing" : ""}`}
        {...(interactive && {
          onPointerDown: (e: PointerEvent) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            drag.current = { x: e.clientX, y: e.clientY, from: { ...view.current }, moved: false };
          },
          onPointerMove: onMove,
          onPointerUp: onUp,
          onPointerCancel: () => { drag.current = null; },
          onPointerLeave: () => setHover(null),
          onKeyDown: onKey,
          onBlur: () => setHover(null),
        })}
      />
      {tip && spot && (
        <p
          className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded bg-white px-2.5 py-1.5 text-sm whitespace-nowrap text-ink"
          style={{ left: clamp(spot.x, 90, (canvas.current?.clientWidth ?? 0) - 90), top: spot.y - 12 }}
        >
          <strong className="font-semibold">{describe(tip[2])}</strong>
          {tip[3] !== "clear" && (tip[3] === "strong" ? ", strongly flagged" : ", some signals")}
          <span className="block text-muted">{day(new Date(tip[1] * 1000).toISOString())}</span>
        </p>
      )}
    </div>
  );
}

const describe = (score: number) =>
  score > 0.6 ? "Very positive" : score > 0.15 ? "Positive" : score >= -0.15 ? "Mixed" : score >= -0.6 ? "Negative" : "Very negative";

function drawValue(c: CanvasRenderingContext2D, x: number, y: number, r: number, value: string, caption?: string) {
  c.fillStyle = "#14203a";
  c.textAlign = "center";
  c.textBaseline = "alphabetic";
  c.font = `680 ${r * 0.56}px "Archivo Variable", sans-serif`;
  c.fillText(value, x, y - r * 0.02);
  if (caption) {
    c.font = `600 ${Math.max(r * 0.13, 11)}px "Archivo Variable", sans-serif`;
    c.fillText(caption, x, y + r * 0.17);
  }
}

function drawDates(
  c: CanvasRenderingContext2D,
  project: (angle: number, radius: number) => { x: number; y: number; depth: number },
  first: number, span: number, cy: number,
) {
  const days = span / 86_400;
  const format = new Intl.DateTimeFormat("en", {
    timeZone: "UTC", month: "short", ...(days > 700 ? { year: "numeric" } : { day: "numeric" }),
  });
  c.font = '500 12px "Archivo Variable", sans-serif';
  c.textBaseline = "middle";
  const steps = 6;
  for (let i = 0; i <= steps; i++) {
    const angle = (i / steps) * (2 * Math.PI - GAP);
    const from = project(angle, OUTER + 0.07);
    const to = project(angle, OUTER + 0.14);
    const text = project(angle, OUTER + 0.2);
    c.strokeStyle = "rgba(163,179,204,0.7)";
    c.lineWidth = 1;
    c.beginPath();
    c.moveTo(from.x, from.y);
    c.lineTo(to.x, to.y);
    c.stroke();
    c.fillStyle = "#a3b3cc";
    const side = Math.cos(Math.atan2(text.y - cy, text.x - c.canvas.clientWidth / 2));
    c.textAlign = side > 0.25 ? "left" : side < -0.25 ? "right" : i === 0 ? "right" : "left";
    c.fillText(format.format(new Date((first + (i / steps) * span) * 1000)), text.x, text.y + (Math.abs(side) < 0.5 ? Math.sign(text.y - cy) * 8 : 0));
  }
}
