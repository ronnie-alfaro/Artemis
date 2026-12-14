import { useEffect, useRef } from "react";
import { mountArtemis } from "./engine";
import type { PersonaMotion } from "./persona-motion";
import { CELL } from "./sprites";

export function ArtemisMascot({ reduced, motion, reaction, speaking }: { reduced: boolean; motion: PersonaMotion; reaction: number; speaking?: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const deer = useRef<HTMLCanvasElement>(null);
  const arrow = useRef<HTMLSpanElement>(null);
  const previousReaction = useRef(reaction);
  useEffect(() => {
    const reactToSave = reaction !== previousReaction.current;
    previousReaction.current = reaction;
    if (host.current && canvas.current && deer.current && arrow.current) {
      return mountArtemis(canvas.current, deer.current, arrow.current, host.current, reduced, motion, reactToSave);
    }
  }, [motion, reaction, reduced]);

  return <div className="artemis-mascot" data-motion-profile={motion} data-speaking={speaking} ref={host} aria-hidden="true">
    <canvas ref={deer} width={CELL} height={CELL}/>
    <span className="mascot-arrow" ref={arrow} hidden/>
    <canvas ref={canvas} width={CELL} height={CELL}/>
  </div>;
}
