import { Icon } from "./ui";
import "./palettes.css";
import "./user-settings.css";

const palettes = [
  { id: "lavender", name: "Lavanda", description: "Púrpura suave y crema" },
  { id: "navy", name: "Azul marino", description: "Azul profundo y gris frío" },
  { id: "emerald", name: "Esmeralda", description: "Verde bosque y salvia" },
  { id: "terracotta", name: "Terracota", description: "Arcilla y arena" },
  { id: "rose", name: "Rosa vintage", description: "Rosa empolvado y ciruela" },
  { id: "graphite", name: "Grafito", description: "Gris carbón y plata" },
] as const;

export type Preferences = {
  theme: "dark" | "light";
  palette: typeof palettes[number]["id"];
  motion: "full" | "reduced";
  density: "comfortable" | "compact";
};

const storageKey = "artemis_preferences";
const defaults: Preferences = { theme: "light", palette: "lavender", motion: "full", density: "comfortable" };

export function readPreferences(): Preferences {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) ?? "{}");
    const palette = palettes.find(item => item.id === saved.palette)?.id ?? defaults.palette;
    return {
      theme: saved.themeRevision === 2 && saved.theme === "dark" ? "dark" : "light",
      palette,
      motion: saved.motion === "reduced" ? "reduced" : "full",
      density: saved.density === "compact" ? "compact" : "comfortable",
    };
  } catch {
    return defaults;
  }
}

export function applyPreferences(preferences: Preferences) {
  Object.assign(document.documentElement.dataset, preferences);
  try {
    localStorage.setItem(storageKey, JSON.stringify({ ...preferences, themeRevision: 2 }));
  } catch {
    // The selected preferences still apply if the browser blocks storage.
  }
}

export function UserSettings({ preferences, onChange }: {
  preferences: Preferences;
  onChange: (value: Preferences) => void;
}) {
  const update = (value: Partial<Preferences>) => onChange({ ...preferences, ...value });
  return <div className="user-settings">
    <header className="user-settings-heading">
      <h1>Ajustes de usuario</h1>
      <p>Las preferencias se guardan en este navegador.</p>
    </header>
    <section className="user-settings-card" aria-labelledby="appearance-title">
      <h2 id="appearance-title">Apariencia</h2>
      <fieldset className="palette-fieldset">
        <legend>Tema de color</legend>
        <div className="palette-grid">
          {palettes.map(palette => <label key={palette.id} className="palette-option" data-palette={palette.id}>
            <input type="radio" name="palette" value={palette.id} aria-label={palette.name}
              checked={preferences.palette === palette.id} onChange={() => update({ palette: palette.id })}/>
            <span className="palette-preview" aria-hidden="true"><span/><span/><span/></span>
            <span className="palette-option-name">{palette.name}</span>
            <span className="palette-description">{palette.description}</span>
          </label>)}
        </div>
      </fieldset>
      <div className="user-settings-mode">
        <h3>Modo de pantalla</h3>
        <div className="preference-options" role="group" aria-label="Modo de pantalla">
          <button aria-pressed={preferences.theme === "light"} onClick={() => update({ theme: "light" })}><Icon name="sun"/>Tema claro</button>
          <button aria-pressed={preferences.theme === "dark"} onClick={() => update({ theme: "dark" })}><Icon name="moon"/>Tema oscuro</button>
        </div>
      </div>
    </section>
    <div className="user-settings-secondary">
      <section className="user-settings-card" aria-labelledby="motion-title">
        <h2 id="motion-title">Movimiento</h2>
        <div className="preference-options" role="group" aria-label="Movimiento">
          <button aria-pressed={preferences.motion === "full"} onClick={() => update({ motion: "full" })}>Animaciones completas</button>
          <button aria-pressed={preferences.motion === "reduced"} onClick={() => update({ motion: "reduced" })}>Menos movimiento</button>
        </div>
      </section>
      <section className="user-settings-card" aria-labelledby="density-title">
        <h2 id="density-title">Densidad</h2>
        <div className="preference-options" role="group" aria-label="Densidad">
          <button aria-pressed={preferences.density === "comfortable"} onClick={() => update({ density: "comfortable" })}>Cómoda</button>
          <button aria-pressed={preferences.density === "compact"} onClick={() => update({ density: "compact" })}>Compacta</button>
        </div>
      </section>
    </div>
  </div>;
}
