use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

#[derive(Clone, Deserialize, Serialize)]
pub struct Policy {
    pub priority: u8,
    pub minimum: usize,
    pub maximum: usize,
    pub enabled: bool,
    pub compression: String,
    pub recovery: String,
}

#[derive(Clone, Deserialize, Serialize)]
pub struct Settings {
    pub budget: usize,
    pub response_reserve: usize,
    pub tool_reserve: usize,
    pub safety_margin: usize,
    pub persona_policy: String,
    pub cache: bool,
    pub deduplicate: bool,
    pub dynamic_tools: bool,
    pub include_dependencies: bool,
    pub max_tools: usize,
    pub tool_threshold: usize,
    pub full_catalog_fallback: bool,
    pub bytes_per_token: usize,
    pub components: BTreeMap<String, Policy>,
}

#[derive(Clone, Deserialize, Serialize)]
pub struct Capability {
    pub capability: String,
    pub description: String,
    pub help: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub dependencies: String,
}

#[derive(Clone, Deserialize, Serialize)]
pub struct Approval {
    pub id: String,
    pub agent: String,
}

#[derive(Clone, Deserialize, Serialize)]
pub struct ContextInput {
    pub version: u8,
    pub instructions: String,
    pub core: String,
    pub extended: String,
    pub greeting: String,
    pub message: String,
    pub image_context: String,
    pub history: Vec<Value>,
    pub summary: Value,
    pub memories: Vec<String>,
    pub skills: Vec<Capability>,
    pub observations: Vec<Value>,
    pub approvals: Vec<Approval>,
    #[serde(default)]
    pub required_tools: Vec<String>,
    pub actions_remaining: u8,
    pub settings: BTreeMap<String, Settings>,
}

#[derive(Clone, Serialize)]
pub struct Section {
    pub name: String,
    pub source: &'static str,
    pub priority: u8,
    pub tokens: usize,
    pub reason: &'static str,
}

#[derive(Clone, Serialize)]
pub struct ContextPackage {
    pub version: u8,
    pub sections: Vec<Section>,
    pub estimated_tokens: usize,
    pub input_budget: usize,
    pub capabilities: Vec<String>,
    pub baseline_tokens: usize,
    pub prompt: String,
}

pub trait TokenEstimator {
    fn estimate(&self, text: &str) -> usize;
}

struct ByteEstimator(usize);
impl TokenEstimator for ByteEstimator {
    fn estimate(&self, text: &str) -> usize {
        text.len().div_ceil(self.0.clamp(1, 8))
    }
}

fn fold(text: &str) -> String {
    text.chars()
        .map(|c| match c {
            'á' | 'à' | 'ä' | 'â' => 'a',
            'é' | 'è' | 'ë' | 'ê' => 'e',
            'í' | 'ì' | 'ï' | 'î' => 'i',
            'ó' | 'ò' | 'ö' | 'ô' => 'o',
            'ú' | 'ù' | 'ü' | 'û' => 'u',
            'ñ' => 'n',
            other => other,
        })
        .collect()
}

fn required_tool(input: &ContextInput, settings: &Settings, capability: &str) -> bool {
    input.actions_remaining > 0
        && (input
            .approvals
            .iter()
            .any(|approval| capability.split('.').next() == Some(approval.agent.as_str()))
            || (settings.components.get("tools").is_some_and(|policy| {
                policy.enabled && policy.recovery != "never"
            }) && input.required_tools.iter().any(|id| id == capability)))
}

fn terms(text: &str) -> BTreeSet<String> {
    fold(&text.to_lowercase())
        .split(|c: char| !c.is_alphanumeric())
        .filter(|word| word.chars().count() >= 4)
        .map(str::to_owned)
        .collect()
}

fn clip(text: &str, max_chars: usize) -> String {
    if text.chars().count() <= max_chars {
        return text.to_string();
    }
    let end = text
        .char_indices()
        .nth(max_chars)
        .map(|(index, _)| index)
        .unwrap_or(text.len());
    let mut cut = text[..end].trim_end().to_string();
    if let Some(space) = cut.rfind(' ') {
        if space >= cut.len() * 3 / 4 {
            cut.truncate(space);
            cut = cut.trim_end().to_string();
        }
    }
    cut.push('…');
    cut
}

fn one_line(text: &str, max_chars: usize) -> String {
    clip(&text.split_whitespace().collect::<Vec<_>>().join(" "), max_chars)
}

/// Words that should select a skill even when its contract is written in another language.
/// They are used for ranking only and are never copied into the prompt.
fn hints(capability: &str) -> &'static str {
    match capability.split('.').next().unwrap_or(capability) {
        "google" => "calendario evento eventos reunion archivo archivos documento documentos agenda",
        "tmdb" => "pelicula peliculas serie series cartelera estreno estrenos actor actores",
        "reminders" => "recuerdame avisame recordatorio manana",
        "seerr" => "watchlist solicitar jellyfin radarr sonarr",
        "usgs" | "terraquake" => "sismo sismos terremoto terremotos temblor temblores magnitud",
        "karakeep" => "marcador marcadores enlace enlaces bookmark",
        "usenet" => "descarga descargas bajar",
        "memory" => "recuerdo recuerdos memoria",
        "charts" => "grafico grafica",
        "whatsapp" => "imagen foto",
        "github" => "repositorio repositorios issue rama commit",
        "codex" | "antigravity" => "codigo programar implementar",
        "curiosity" => "openapi",
        "substack" => "nota notas comentario comentarios",
        "browser" => "navegador pagina",
        _ => "",
    }
}

fn overlaps(query: &BTreeSet<String>, words: &BTreeSet<String>) -> usize {
    let mut score = query.intersection(words).count();
    for term in query {
        if term.chars().count() < 6 {
            continue;
        }
        let prefix: String = term.chars().take(6).collect();
        if matches!(prefix.as_str(), "consult" | "buscar" | "quiere" | "puedes" | "recient") {
            continue;
        }
        if words.iter().any(|word| {
            word.chars().count() >= 6 && word != term && word.starts_with(&prefix)
        }) {
            score += 1;
        }
    }
    score
}

struct CapabilityContextSelector;
impl CapabilityContextSelector {
    fn select(input: &ContextInput, settings: &Settings) -> Vec<Capability> {
        if input.actions_remaining == 0 {
            return vec![];
        }
        let query = terms(&input.message);
        let mut ranked: Vec<_> = input
            .skills
            .iter()
            .map(|skill| {
                let mut words = terms(&format!(
                    "{} {} {}",
                    skill.capability, skill.description, skill.help
                ));
                words.extend(terms(hints(&skill.capability)));
                let score = overlaps(&query, &words);
                (score, skill)
            })
            .collect();
        let required = |skill: &Capability| required_tool(input, settings, &skill.capability);
        ranked.sort_by(|(a_score, a), (b_score, b)| {
            required(b)
                .cmp(&required(a))
                .then(b_score.cmp(a_score))
                .then(a.capability.cmp(&b.capability))
        });
        if !settings.dynamic_tools
            || (settings.full_catalog_fallback
                && ranked
                    .first()
                    .is_none_or(|item| item.0 < settings.tool_threshold))
        {
            return ranked.into_iter().map(|(_, skill)| skill.clone()).collect();
        }
        let (required, candidates): (Vec<_>, Vec<_>) =
            ranked.into_iter().partition(|(_, skill)| required(skill));
        let mut chosen: Vec<Capability> = required
            .into_iter()
            .chain(
                candidates
                    .into_iter()
                    .filter(|(score, _)| *score >= settings.tool_threshold)
                    .take(settings.max_tools),
            )
            .map(|(_, skill)| skill.clone())
            .collect();
        if settings.include_dependencies {
            let authorized: BTreeMap<_, _> = input
                .skills
                .iter()
                .map(|skill| (skill.capability.as_str(), skill))
                .collect();
            let mut visited: BTreeSet<_> = chosen
                .iter()
                .map(|skill| skill.capability.clone())
                .collect();
            let mut cursor = 0;
            while cursor < chosen.len() {
                let dependencies: Vec<_> = chosen[cursor]
                    .dependencies
                    .split(',')
                    .filter_map(|id| authorized.get(id.trim()))
                    .filter(|skill| visited.insert(skill.capability.clone()))
                    .map(|skill| (*skill).clone())
                    .collect();
                chosen.extend(dependencies);
                cursor += 1;
            }
        }
        chosen
    }
}

struct ConversationContextManager;
impl ConversationContextManager {
    fn history(history: &[Value], message: &str) -> Vec<Value> {
        let query = terms(message);
        let mut ranked: Vec<_> = history
            .iter()
            .enumerate()
            .map(|(index, item)| {
                let said = format!(
                    "{} {}",
                    item.get("message").and_then(Value::as_str).unwrap_or(""),
                    item.get("reply").and_then(Value::as_str).unwrap_or("")
                );
                let score = overlaps(&query, &terms(&said));
                (index, score, item)
            })
            .collect();
        ranked.sort_by_key(|(index, score, _)| {
            (
                std::cmp::Reverse(*index + 2 >= history.len()),
                std::cmp::Reverse(*score),
                std::cmp::Reverse(*index),
            )
        });
        let total = history.len();
        ranked
            .into_iter()
            .map(|(index, _, item)| {
                // The latest turns carry the thread. Older ones only need a reminder.
                let limit = if index + 2 >= total { 900 } else { 320 };
                json!({
                    "ordinal": item.get("ordinal").cloned().unwrap_or(Value::Null),
                    "message": clip(item.get("message").and_then(Value::as_str).unwrap_or(""), limit),
                    "reply": clip(item.get("reply").and_then(Value::as_str).unwrap_or(""), limit),
                })
            })
            .collect()
    }
}

fn render_summary(value: &Value) -> String {
    let Some(summary) = value.as_object() else {
        return String::new();
    };
    summary
        .iter()
        .flat_map(|(key, entry)| {
            entry
                .as_array()
                .into_iter()
                .flatten()
                .filter_map(Value::as_str)
                .filter(|text| !text.trim().is_empty())
                .map(|text| format!("{key}: {text}"))
                .collect::<Vec<_>>()
        })
        .collect::<Vec<_>>()
        .join("\n")
}

fn render_turn(input: &ContextInput) -> String {
    let mut text = format!("Mensaje:\n{}", input.message);
    if !input.image_context.trim().is_empty() {
        text.push_str("\nImagen:\n");
        text.push_str(&clip(input.image_context.trim(), 1500));
    }
    if !input.approvals.is_empty() {
        text.push_str("\nAprobaciones:");
        for approval in &input.approvals {
            text.push_str(&format!("\n{} {}", approval.id, approval.agent));
        }
    }
    if !input.observations.is_empty() {
        text.push_str("\nObservaciones:");
        for item in &input.observations {
            let capability = item
                .get("capability")
                .and_then(Value::as_str)
                .unwrap_or("resultado");
            let result = item.get("result").and_then(Value::as_str).unwrap_or("");
            text.push_str(&format!("\n{capability}: {}", clip(result, 1600)));
        }
    }
    text.push_str(&format!(
        "\nAcciones restantes: {}",
        input.actions_remaining
    ));
    text
}

fn rendered(name: &str, item: &Value) -> String {
    if let Some(text) = item.as_str() {
        return text.trim().to_string();
    }
    match name {
        "history" => format!(
            "U: {}\nA: {}",
            item.get("message").and_then(Value::as_str).unwrap_or(""),
            item.get("reply").and_then(Value::as_str).unwrap_or("")
        ),
        "tools" => {
            let capability = item.get("capability").and_then(Value::as_str).unwrap_or("");
            let description = one_line(
                item.get("description").and_then(Value::as_str).unwrap_or(""),
                160,
            );
            let help = item.get("help").and_then(Value::as_str).unwrap_or("").trim();
            match (description.is_empty(), help.is_empty()) {
                (false, false) => format!("{capability}: {description}\n{help}"),
                (false, true) => format!("{capability}: {description}"),
                (true, false) => format!("{capability}\n{help}"),
                (true, true) => capability.to_string(),
            }
        }
        "summary" => render_summary(item),
        "additional" => {
            let greeting = item
                .get("greeting")
                .and_then(Value::as_str)
                .unwrap_or("")
                .trim();
            if greeting.is_empty() {
                String::new()
            } else {
                format!("Saludo: {greeting}")
            }
        }
        _ => String::new(),
    }
}

pub struct ContextBuilder;
impl ContextBuilder {
    pub fn build(input: &ContextInput, provider: &str) -> Option<ContextPackage> {
        let settings = input.settings.get(provider)?;
        if input.version != 1 {
            return None;
        }
        let estimator = ByteEstimator(settings.bytes_per_token);
        let budget = settings.budget.checked_sub(
            settings
                .response_reserve
                .checked_add(settings.tool_reserve)?
                .checked_add(settings.safety_margin)?,
        )?;
        let instructions = input.instructions.trim().to_string();
        let protected = render_turn(input);
        let identity = format!("Identidad: {}", input.core);
        // Header lines for the optional sections are paid up front so the final prompt fits.
        let required = estimator.estimate(&format!("{instructions}\n{identity}\n{protected}")) + 24;
        if required > budget
            || estimator.estimate(&input.core) > settings.components.get("core")?.maximum
        {
            return None;
        }
        let query = terms(&input.message);
        let expressive = [
            "humor",
            "chiste",
            "creativo",
            "historia",
            "siento",
            "triste",
            "filosofia",
            "poema",
        ]
        .iter()
        .any(|word| query.contains(*word));
        let extended: Vec<_> = input
            .extended
            .split_terminator('\n')
            .filter(|line| !line.trim().is_empty())
            .filter(|line| match settings.persona_policy.as_str() {
                "FULL_PERSONA" => true,
                _ if settings
                    .components
                    .get("extended")
                    .is_some_and(|policy| policy.recovery == "always") =>
                {
                    true
                }
                "CORE_ONLY" => false,
                mode => (mode == "ADAPTIVE" && expressive) || !query.is_disjoint(&terms(line)),
            })
            .map(|line| json!(line))
            .collect();
        let skills = CapabilityContextSelector::select(input, settings);
        let history = ConversationContextManager::history(&input.history, &input.message);
        let mut known = BTreeSet::new();
        if settings.deduplicate {
            known.insert(input.message.trim().to_lowercase());
            if let Some(summary) = input.summary.as_object() {
                for entry in summary
                    .values()
                    .filter_map(Value::as_array)
                    .flatten()
                    .filter_map(Value::as_str)
                {
                    known.insert(entry.trim().to_lowercase());
                }
            }
            for text in input
                .history
                .iter()
                .filter_map(|turn| turn.get("message").and_then(Value::as_str))
            {
                known.insert(text.trim().to_lowercase());
            }
        }
        let memories = input
            .memories
            .iter()
            .filter(|text| !settings.deduplicate || known.insert(text.trim().to_lowercase()))
            .map(|text| json!(text))
            .collect();
        let tools_policy = settings.components.get("tools")?;
        let catalog_open = tools_policy.enabled
            && tools_policy.recovery != "never"
            && input.actions_remaining > 0;
        let covered: BTreeSet<_> = skills.iter().map(|skill| skill.capability.as_str()).collect();
        let partial = catalog_open
            && input
                .skills
                .iter()
                .any(|skill| !covered.contains(skill.capability.as_str()));
        let mut tool_items = Vec::new();
        if partial {
            let mut lines: Vec<_> = input
                .skills
                .iter()
                .map(|skill| {
                    format!(
                        "{}: {}",
                        skill.capability,
                        one_line(&skill.description, 160)
                    )
                })
                .collect();
            lines.sort();
            tool_items.push(json!(lines.join("\n")));
        }
        for skill in &skills {
            if partial {
                if !skill.help.trim().is_empty() {
                    tool_items.push(json!({"capability": skill.capability, "help": skill.help.trim()}));
                }
            } else if !skill.help.trim().is_empty() || !skill.description.trim().is_empty() {
                tool_items.push(json!(skill));
            }
        }
        let groups = [
            ("extended", "agent_persona", extended),
            ("history", "bridge_turns", history),
            (
                "summary",
                "bridge_context_summaries",
                vec![input.summary.clone()],
            ),
            ("memory", "agent_memory", memories),
            ("tools", "authorized_catalog", tool_items),
            (
                "additional",
                "turn",
                vec![json!({"greeting": input.greeting})],
            ),
        ];
        let mut selections: BTreeMap<&str, Vec<Value>> = BTreeMap::new();
        let mut sections = vec![
            Section {
                name: "core".into(),
                source: "agent_persona_or_channel",
                priority: 255,
                tokens: estimator.estimate(&input.core),
                reason: "protected",
            },
            Section {
                name: "operations".into(),
                source: "authorized_turn",
                priority: 255,
                tokens: estimator
                    .estimate(&protected)
                    .saturating_sub(estimator.estimate(&input.message)),
                reason: "protected",
            },
        ];
        let mut ordered: Vec<_> = groups.iter().collect();
        let continuity = input.history.len() >= 6
            || query.iter().any(|term| {
                [
                    "antes",
                    "segundo",
                    "primero",
                    "anterior",
                    "acuerdate",
                    "recuerdas",
                ]
                .contains(&term.as_str())
            });
        let priority = |name| {
            let configured = settings
                .components
                .get(name)
                .map_or(0, |item| item.priority);
            let boost = match name {
                "history" | "summary" if continuity => 20,
                "memory" if query.contains("recuerdas") || query.contains("acuerdate") => 30,
                _ => 0,
            };
            configured.saturating_add(boost)
        };
        let protected_catalog = skills
            .iter()
            .any(|skill| required_tool(input, settings, &skill.capability));
        ordered.sort_by_key(|(name, _, _)| {
            (
                name != &"tools" || !protected_catalog,
                std::cmp::Reverse(priority(*name)),
                *name,
            )
        });
        let mut remaining = budget - required;
        for (name, source, items) in ordered {
            let mut selected = Vec::new();
            let mut used = 0;
            let policy = settings.components.get(*name)?;
            let protected_tools = *name == "tools" && protected_catalog;
            if (policy.enabled && policy.recovery != "never") || protected_tools {
                for (index, item) in items.iter().enumerate() {
                    let required_contract = protected_tools
                        && item
                            .get("capability")
                            .and_then(Value::as_str)
                            .is_some_and(|id| required_tool(input, settings, id));
                    if protected_tools
                        && (!policy.enabled || policy.recovery == "never")
                        && !required_contract
                    {
                        continue;
                    }
                    if item.is_null() {
                        continue;
                    }
                    let rendered = rendered(name, item);
                    if rendered.is_empty() {
                        continue;
                    }
                    let cost = estimator.estimate(&rendered) + 1;
                    if cost + used <= policy.maximum && cost <= remaining {
                        selected.push((index, item.clone()));
                        used += cost;
                        remaining -= cost;
                    } else if required_contract {
                        return None;
                    } else if policy.compression == "omit" {
                        break;
                    }
                }
            }
            if !protected_tools && used < policy.minimum {
                selected.clear();
                remaining += used;
                used = 0;
            }
            let reason = if selected.is_empty() {
                "not_relevant_disabled_or_budget"
            } else if selected.len() < items.len() {
                "partially_included"
            } else {
                "included"
            };
            if *name == "history" {
                selected.sort_by_key(|(_, item)| item.get("ordinal").and_then(Value::as_u64));
            }
            selections.insert(name, selected.into_iter().map(|(_, item)| item).collect());
            sections.push(Section {
                name: name.to_string(),
                source,
                priority: priority(name),
                tokens: used,
                reason,
            });
        }
        // The index lists every assigned skill, so any of them may be selected.
        // A disabled catalog keeps the allow-list equal to the contracts that were included.
        let capabilities = if catalog_open {
            input
                .skills
                .iter()
                .map(|skill| skill.capability.clone())
                .collect()
        } else {
            selections
                .get("tools")
                .map(|items| {
                    items
                        .iter()
                        .filter_map(|item| item.get("capability").and_then(Value::as_str))
                        .map(str::to_owned)
                        .collect()
                })
                .unwrap_or_default()
        };
        let mut parts = vec![instructions, identity];
        for (name, header) in [
            ("extended", ""),
            ("tools", "Habilidades:"),
            ("summary", "Resumen:"),
            ("history", "Historial:"),
            ("memory", "Recuerdos:"),
            ("additional", ""),
        ] {
            let body = selections
                .get(name)
                .map(|items| {
                    items
                        .iter()
                        .map(|item| rendered(name, item))
                        .filter(|text| !text.is_empty())
                        .collect::<Vec<_>>()
                        .join("\n")
                })
                .unwrap_or_default();
            if body.is_empty() {
                continue;
            }
            parts.push(if header.is_empty() {
                body
            } else {
                format!("{header}\n{body}")
            });
        }
        parts.push(protected);
        let prompt = parts.join("\n");
        let estimated_tokens = estimator.estimate(&prompt);
        if estimated_tokens > budget {
            return None;
        }
        let baseline = json!({"persona": input.extended, "message": input.message, "history": input.history,
            "skills": input.skills, "observations": input.observations, "greeting": input.greeting,
            "image_context": input.image_context, "actions_remaining": input.actions_remaining});
        Some(ContextPackage {
            version: 1,
            sections,
            estimated_tokens,
            input_budget: budget,
            capabilities,
            baseline_tokens: estimator.estimate(&format!("{}\n\n{baseline}", input.instructions)),
            prompt,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture() -> ContextInput {
        let settings = Settings {
            budget: 4096,
            response_reserve: 700,
            tool_reserve: 300,
            safety_margin: 128,
            persona_policy: "ADAPTIVE".into(),
            cache: true,
            deduplicate: true,
            dynamic_tools: true,
            include_dependencies: true,
            max_tools: 1,
            tool_threshold: 1,
            full_catalog_fallback: false,
            bytes_per_token: 3,
            components: [
                "core",
                "history",
                "extended",
                "memory",
                "summary",
                "operations",
                "tools",
                "additional",
            ]
            .into_iter()
            .map(|name| {
                (
                    name.into(),
                    Policy {
                        priority: 60,
                        minimum: 0,
                        maximum: 400,
                        enabled: true,
                        compression: "select".into(),
                        recovery: "relevant".into(),
                    },
                )
            })
            .collect(),
        };
        ContextInput {
            version: 1,
            instructions: "Reglas: conserva autorizaciones.".into(),
            core: "Soy Artemis. Respondo en español.".into(),
            extended: "Me gusta el humor sutil.\nUso empatía al escribir historias.".into(),
            greeting: String::new(),
            message: "Busca Matrix".into(),
            image_context: String::new(),
            history: vec![json!({"ordinal": 555,"message": "Matrix", "reply": "Opción 42"})],
            summary: Value::Null,
            memories: vec![
                "Matrix".into(),
                "Me pidió recordar su película favorita.".into(),
            ],
            skills: vec![
                Capability {
                    capability: "seerr.media".into(),
                    description: "Busca películas".into(),
                    help: "buscar Matrix".into(),
                    dependencies: String::new(),
                },
                Capability {
                    capability: "karakeep.bookmarks".into(),
                    description: "Marcadores".into(),
                    help: "enlaces guardados".into(),
                    dependencies: String::new(),
                },
            ],
            observations: vec![],
            approvals: vec![],
            required_tools: vec![],
            actions_remaining: 4,
            settings: [("codex".into(), settings.clone()), ("agy".into(), settings)].into(),
        }
    }

    #[test]
    fn selects_identity_and_authorized_tools_without_duplicate_memory() {
        let input = fixture();
        let context = ContextBuilder::build(&input, "codex").unwrap();
        let failover = ContextBuilder::build(&input, "agy").unwrap();
        assert_eq!(context.prompt, failover.prompt);
        assert!(context.prompt.contains(&input.core));
        assert!(!context.prompt.contains("humor sutil"));
        assert_eq!(context.capabilities, ["seerr.media", "karakeep.bookmarks"]);
        assert!(context.prompt.contains("buscar Matrix"));
        assert!(context.prompt.contains("karakeep.bookmarks: Marcadores"));
        assert!(!context.prompt.contains("enlaces guardados"));
        assert!(context.prompt.contains("favorita"));
        assert!(!context.prompt.lines().any(|line| line == "Matrix"));
        assert!(context.estimated_tokens <= context.input_budget);
    }

    #[test]
    fn keeps_requested_chart_contract_with_dynamic_tools_and_a_followup() {
        let mut input = fixture();
        input.message = "dame solo el de la magnitud entonces".into();
        input.required_tools = vec!["charts.render".into(), "private.admin".into()];
        input.skills.push(Capability {
            capability: "charts.render".into(),
            description: "Genera gráficos".into(),
            help: "Usa valores numéricos para el gráfico".into(),
            dependencies: String::new(),
        });
        let package = ContextBuilder::build(&input, "codex").unwrap();
        assert_eq!(
            package.capabilities,
            ["seerr.media", "karakeep.bookmarks", "charts.render"]
        );
        assert!(package.prompt.contains("charts.render"));
        assert!(package.prompt.contains("valores numéricos"));
        assert!(!package.prompt.contains("private.admin"));
        assert!(!package.prompt.contains("buscar Matrix"));
        assert!(package.estimated_tokens <= package.input_budget);
        input.actions_remaining = 0;
        assert!(ContextBuilder::build(&input, "codex").unwrap().capabilities.is_empty());
    }

    #[test]
    fn resolves_only_dependencies_present_in_the_authorized_catalog() {
        let mut input = fixture();
        input.skills[0].dependencies = "karakeep.bookmarks,private.admin".into();
        let package = ContextBuilder::build(&input, "codex").unwrap();
        assert_eq!(package.capabilities, ["seerr.media", "karakeep.bookmarks"]);
        assert!(!package
            .capabilities
            .iter()
            .any(|cap| cap == "private.admin"));
    }

    #[test]
    fn includes_extended_when_relevant_and_keeps_protected_state() {
        let mut input = fixture();
        input.message = "¿Y con humor?".into();
        input.approvals.push(Approval {
            id: "real-approval-id".into(),
            agent: "karakeep".into(),
        });
        input
            .observations
            .push(json!({"capability": "seerr.media", "result": "Matrix encontrado"}));
        input
            .settings
            .get_mut("agy")
            .unwrap()
            .components
            .get_mut("tools")
            .unwrap()
            .enabled = false;
        let context = ContextBuilder::build(&input, "agy").unwrap();
        assert!(context.prompt.contains("humor sutil"));
        assert!(context.prompt.contains("real-approval-id"));
        assert!(context.prompt.contains("Matrix encontrado"));
        assert_eq!(context.capabilities, ["karakeep.bookmarks"]);
    }

    #[test]
    fn lower_budget_drops_optional_material_and_never_truncates_message() {
        let mut input = fixture();
        for ordinal in 0..8 {
            input
                .history
                .push(json!({"ordinal":ordinal,"message": "a".repeat(400),"reply":"42"}));
        }
        for settings in input.settings.values_mut() {
            settings.components.get_mut("history").unwrap().maximum = 2000;
        }
        let large = ContextBuilder::build(&input, "codex").unwrap();
        let small = input.settings.get_mut("agy").unwrap();
        small.budget = 1640;
        let context = ContextBuilder::build(&input, "agy").unwrap();
        assert!(context.estimated_tokens <= context.input_budget);
        assert!(context.estimated_tokens < large.estimated_tokens);
        assert!(context.prompt.contains(&input.message));
        input.message = "x".repeat(9000);
        assert!(ContextBuilder::build(&input, "agy").is_none());
    }

    #[test]
    fn benchmark_comparable_technical_turn() {
        let mut input = fixture();
        input.extended += &"Un ejemplo extenso de estilo y narración.\n".repeat(40);
        for ordinal in 0..8 {
            input.history.push(
                json!({"ordinal":ordinal,"message": "Consulta anterior ".repeat(12),
                "reply": "Respuesta de referencia ".repeat(12)}),
            );
        }
        input.history.remove(0);
        let package = ContextBuilder::build(&input, "codex").unwrap();
        println!(
            "Componente Rust: {} estimados de entrada frente a {} estimados del mismo turno",
            package.estimated_tokens, package.baseline_tokens
        );
        assert!(package.estimated_tokens < package.baseline_tokens);
        assert!(package.prompt.contains("Soy Artemis"));
        assert!(package.capabilities.contains(&"seerr.media".into()));
        assert!(package.prompt.contains("Respuesta de referencia"));
    }

    #[test]
    fn unrelated_turn_keeps_skill_names_and_omits_their_contracts() {
        let mut input = fixture();
        input.message = "Hola".into();
        input.skills[1].help = "X".repeat(500);
        let context = ContextBuilder::build(&input, "codex").unwrap();
        assert!(context.prompt.contains("karakeep.bookmarks: Marcadores"));
        assert!(context.prompt.contains("seerr.media: Busca películas"));
        assert!(!context.prompt.contains("buscar Matrix"));
        assert!(!context.prompt.contains(&"X".repeat(40)));
        assert_eq!(context.capabilities, ["seerr.media", "karakeep.bookmarks"]);
    }

    #[test]
    fn history_omits_tool_payloads_and_clips_observations() {
        let mut input = fixture();
        input.history = vec![json!({
            "ordinal": 1,
            "message": "antiguo",
            "reply": "Y".repeat(2000),
            "context_results": [{"result": "NO_DEBE_APARECER"}]
        })];
        input.observations.push(json!({
            "capability": "seerr.media",
            "result": format!("{}FIN", "D".repeat(3000))
        }));
        let context = ContextBuilder::build(&input, "codex").unwrap();
        assert!(!context.prompt.contains("NO_DEBE_APARECER"));
        assert!(context.prompt.contains("antiguo"));
        assert!(!context.prompt.contains(&"Y".repeat(950)));
        assert!(context.prompt.contains("seerr.media:"));
        assert!(!context.prompt.contains("FIN"));
    }
}
