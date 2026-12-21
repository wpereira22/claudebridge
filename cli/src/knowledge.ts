import * as fs from "node:fs";
import * as path from "node:path";

const KNOWLEDGE_DIR = path.join(__dirname, "..", "knowledge");

export function loadGrooves(): Record<string, any> {
  return JSON.parse(fs.readFileSync(path.join(KNOWLEDGE_DIR, "grooves.json"), "utf8"));
}

export function loadChains(): Record<string, any> {
  return JSON.parse(fs.readFileSync(path.join(KNOWLEDGE_DIR, "chains.json"), "utf8"));
}

export function loadResearch(query: string): string | null {
  const slug = slugify(query);
  const file = path.join(KNOWLEDGE_DIR, "research", `${slug}.md`);
  try { return fs.readFileSync(file, "utf8"); } catch { return null; }
}

export function saveResearch(query: string, content: string): void {
  const slug = slugify(query);
  const file = path.join(KNOWLEDGE_DIR, "research", `${slug}.md`);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, content, "utf8");
}

export function listResearch(): string[] {
  const dir = path.join(KNOWLEDGE_DIR, "research");
  try { return fs.readdirSync(dir).filter(f => f.endsWith(".md")); }
  catch { return []; }
}

function slugify(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

export function knowledgeContext(topic: string): string {
  const grooves = loadGrooves();
  const chains = loadChains();
  const research = loadResearch(topic);

  const parts: string[] = [
    `## Groove styles available: ${Object.keys(grooves).join(", ")}`,
    `## Chain types available: ${Object.keys(chains).join(", ")}`,
  ];
  if (research) parts.push(`## Research notes on "${topic}":\n${research}`);
  return parts.join("\n\n");
}
