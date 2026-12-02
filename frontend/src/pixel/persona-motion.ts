export const motionProfiles = {
  balanced: { label: "Equilibrado", gesture: "Carrera y tiro con arco", speed: 112, cadence: 12, pose: "archery", pause: 0 },
  calm: { label: "Tranquilo", gesture: "Paseo con pausas", speed: 52, cadence: 5, pose: "idle", pause: 1.2 },
  curious: { label: "Curioso", gesture: "Se detiene y saluda", speed: 76, cadence: 8, pose: "wave", pause: .75 },
  energetic: { label: "Enérgico", gesture: "Carrera rápida y saltos", speed: 150, cadence: 15, pose: "jump", pause: 0 },
} as const;

export type PersonaMotion = keyof typeof motionProfiles;

export function personaMotion(persona: string): PersonaMotion {
  const description = persona.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const traits = [
    { name: "calm", words: /\b(tranquil[oa]s?|tranquilamente|seren[oa]s?|serenidad|pausad[oa]s?|calma|calmad[oa]s?|pacientes?|calm|patient|gentle|relaxed)\b/g },
    { name: "curious", words: /\b(curios[oa]s?|observador(?:a|es|as)?|inquisitiv[oa]s?|curious|inquisitive|observant)\b/g },
    { name: "energetic", words: /\b(energic[oa]s?|entusiastas?|vivaz|dinamic[oa]s?|energia|energetic|enthusiastic|playful|lively)\b/g },
  ] as const;
  const scores = traits.map(({ name, words }) => ({
    name,
    score: [...description.matchAll(words)].filter(match =>
      !/\b(no\s+(?:(?:es|eres|seas|soy|sea|muy|tan)\s+){0,2}|nunca\s+|sin\s+|not\s+(?:very\s+)?)$/
        .test(description.slice(Math.max(0, match.index - 32), match.index)),
    ).length,
  })).sort((a, b) => b.score - a.score);
  return scores[0].score > scores[1].score ? scores[0].name : "balanced";
}
