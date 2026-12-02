import { ARCHERY, CELL, makeDeerSheet, makeSpriteSheet, POSES } from "./sprites";
import { motionProfiles, type PersonaMotion } from "./persona-motion";

const firstShot = .7;
const shotInterval = 2.1;
const drawTime = .26;
const arrowSpeed = 440;
const interval = 1000 / 24;

function drawFrame(context: CanvasRenderingContext2D, atlas: HTMLCanvasElement, frame: number, face: number) {
  context.clearRect(0, 0, CELL, CELL);
  context.save();
  context.translate(face === -1 ? CELL : 0, 0);
  context.scale(face, 1);
  context.drawImage(atlas, frame * CELL, 0, CELL, CELL, 0, 0, CELL, CELL);
  context.restore();
}

export function mountArtemis(
  canvas: HTMLCanvasElement, deer: HTMLCanvasElement, arrow: HTMLElement, host: HTMLElement,
  reduced: boolean, motionProfile: PersonaMotion, reactToSave: boolean,
) {
  if (typeof ResizeObserver === "undefined") return;
  const ctx = canvas.getContext("2d");
  const deerCtx = deer.getContext("2d");
  const atlas = makeSpriteSheet();
  const deerAtlas = makeDeerSheet();
  if (!ctx || !deerCtx || !atlas || !deerAtlas) return;

  const artemisContext = ctx;
  const deerContext = deerCtx;
  const artemisFrames = atlas;
  const deerFrames = deerAtlas;
  const motion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  const profile = motionProfiles[motionProfile];
  const archery = profile.pose === "archery";
  deer.hidden = !archery;
  arrow.hidden = true;
  let width = 0;
  let size = 0;
  let direction: 1 | -1 = 1;
  let elapsed = 0;
  let previous = 0;
  let request = 0;
  let lastFrame = -1;
  let lastDeerFrame = -1;
  let lastDirection = 0;
  let nextShot = firstShot;
  let reactionTime = reactToSave ? .85 : 0;
  let flight: { x: number; y: number; age: number } | undefined;

  function position(distance: number) {
    return direction === 1 ? distance - size : width - distance;
  }

  function draw(frame: number, deerFrame: number, x: number, deerX: number, face: number, lift = 0) {
    if (frame !== lastFrame || face !== lastDirection) {
      drawFrame(artemisContext, artemisFrames, frame, face);
      lastFrame = frame;
    }
    if (deerFrame !== lastDeerFrame || face !== lastDirection) {
      drawFrame(deerContext, deerFrames, deerFrame, face);
      lastDeerFrame = deerFrame;
    }
    lastDirection = face;
    canvas.style.transform = `translate(${Math.round(x)}px, ${-Math.round(lift)}px)`;
    deer.style.transform = `translateX(${Math.round(deerX)}px)`;
  }

  function drawChase() {
    const distance = profile.speed * elapsed;
    const x = position(distance);
    const deerDistance = distance + size * .85 + 19 * elapsed + 8 * Math.sin(elapsed * 1.6);
    const stride = Math.floor(elapsed * profile.cadence) % 4;
    const bob = stride % 2;
    const handX = x + size * (direction === 1 ? 21 / CELL : 3 / CELL);
    if (elapsed >= nextShot) {
      if (handX > 0 && handX < width) {
        flight = { x: handX, y: size * (11.5 - bob) / CELL - 2.5, age: 0 };
      }
      nextShot += shotInterval;
    }

    const aiming = nextShot - elapsed <= drawTime;
    const releasing = nextShot - elapsed >= shotInterval - .14;
    const frame = aiming ? ARCHERY.draw + stride : releasing ? ARCHERY.release + stride : POSES.run + stride;
    draw(frame, 1 + Math.floor(deerDistance / 7) % 4, x, position(deerDistance), direction);
  }

  function pauseStart() {
    return (width + size) * .5 / profile.speed;
  }

  function drawPersona() {
    const pausedFor = Math.min(profile.pause, Math.max(0, elapsed - pauseStart()));
    const walkingTime = elapsed - pausedFor;
    const stride = Math.floor(walkingTime * profile.cadence) % 4;
    const resting = pausedFor > 0 && pausedFor < profile.pause;
    const gesture = profile.pose === "wave" ? POSES.wave + Math.floor(elapsed * 8) % 2 : POSES.idle;
    const jumpProgress = (elapsed % 1.45 - 1.12) / .33;
    const jump = profile.pose === "jump" && jumpProgress > 0;
    draw(resting ? gesture : jump ? POSES.jump : POSES.run + stride, 0,
      position(walkingTime * profile.speed), 0, direction, jump ? size * .24 * Math.sin(jumpProgress * Math.PI) : 0);
  }

  function drawReaction() {
    const frame = profile.pose === "idle" ? POSES.idle
      : profile.pose === "jump" ? POSES.jump : POSES.wave + Math.floor(reactionTime * 8) % 2;
    const lift = profile.pose === "jump" ? size * .24 * Math.sin(reactionTime / .85 * Math.PI) : 0;
    draw(frame, 0, Math.max(0, width - size), Math.max(0, width - 2 * size), -1, lift);
  }

  function drawArrow(dt: number) {
    if (flight) {
      const t = flight.age;
      const x = flight.x + direction * arrowSpeed * t;
      // The arrow rises slightly on release and drops toward the ground.
      const y = flight.y + 28 * t - 135 * t * t;
      if (x < -18 || x > width + 18 || y <= 0) {
        flight = undefined;
      } else {
        const angle = Math.atan2(270 * t - 28, arrowSpeed);
        arrow.style.transform = `translate(${x}px, ${-y}px) scaleX(${direction}) rotate(${angle}rad)`;
        flight.age += dt;
      }
    }
    arrow.hidden = !flight;
  }

  function step(now: number) {
    if (!previous) previous = now;
    const delta = now - previous;
    if (delta >= interval) {
      const remainder = delta % interval;
      const dt = Math.min((delta - remainder) / 1000, .075);
      previous = now - remainder;
      if (reactionTime > 0) {
        reactionTime = Math.max(0, reactionTime - dt);
        drawReaction();
      } else {
        elapsed += dt;
        if (profile.speed * (elapsed - profile.pause) >= width + size && !flight) {
          direction = direction === 1 ? -1 : 1;
          elapsed = 0;
          nextShot = firstShot;
        }
        if (archery) {
          drawChase();
          drawArrow(dt);
        } else {
          drawPersona();
        }
      }
    }
    request = requestAnimationFrame(step);
  }

  function syncMotion() {
    cancelAnimationFrame(request);
    previous = 0;
    if (reduced || motion?.matches || width < size * 2) {
      elapsed = 0;
      reactionTime = 0;
      nextShot = firstShot;
      flight = undefined;
      arrow.hidden = true;
      const x = Math.max(0, width - size);
      draw(POSES.idle, 0, x, Math.max(0, x - size), -1);
    } else if (!document.hidden) {
      if (reactionTime > 0) drawReaction();
      else if (archery) drawChase();
      else drawPersona();
      request = requestAnimationFrame(step);
    }
  }

  const observer = new ResizeObserver(() => {
    width = host.clientWidth;
    size = canvas.clientWidth;
    syncMotion();
  });
  observer.observe(host);
  motion?.addEventListener("change", syncMotion);
  document.addEventListener("visibilitychange", syncMotion);
  return () => {
    observer.disconnect();
    motion?.removeEventListener("change", syncMotion);
    document.removeEventListener("visibilitychange", syncMotion);
    cancelAnimationFrame(request);
  };
}
