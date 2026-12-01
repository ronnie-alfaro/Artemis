import { Icon, type IconName } from "./ui";

type Metric = { icon: IconName; label: string; value: string; note?: string; action?: () => void };

export function DashboardMetrics({ metrics, label = "Resumen del sistema" }: { metrics: Metric[]; label?: string }) {
  return <section className="home-metrics" aria-label={label}>
    {metrics.map(({ icon, label, value, note, action }) => {
      const content = <>
        <span className="home-metric-top"><span className="home-icon"><Icon name={icon}/></span>{action && <Icon name="arrow" size={16}/>}</span>
        <span className="home-metric-label">{label}</span>
        <strong>{value}</strong>
        {note && <small>{note}</small>}
      </>;
      return action ? <button className="home-metric" key={label} onClick={action}>{content}</button>
        : <article className="home-metric" key={label}>{content}</article>;
    })}
  </section>;
}
