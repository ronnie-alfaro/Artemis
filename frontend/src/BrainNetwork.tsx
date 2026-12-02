import { Icon } from "./ui";

const branches = [
  { id: "memories", label: "Recuerdos", icon: "brain" },
  { id: "relations", label: "Relaciones", icon: "webhook" },
  { id: "contracts", label: "Herramientas nativas", icon: "tools" },
  { id: "minions", label: "Minions", icon: "agents" },
] as const;

export type BrainBranch = typeof branches[number]["id"];

export function BrainNetwork({ selected, onSelect }: {
  selected: BrainBranch;
  onSelect: (branch: BrainBranch) => void;
}) {
  return <div className="brain-network" role="group" aria-label="Áreas conectadas de Cerebro">
    <div className="brain-network-hub">
      <Icon name="brain" size={28}/>
      <strong>Artemis</strong>
    </div>
    {branches.map(branch => <div className="brain-network-branch" key={branch.id} data-selected={selected === branch.id}>
      <button type="button" aria-pressed={selected === branch.id} aria-controls="brain-detail" onClick={() => onSelect(branch.id)}>
        <Icon name={branch.icon} size={19}/><span>{branch.label}</span>
      </button>
    </div>)}
  </div>;
}
