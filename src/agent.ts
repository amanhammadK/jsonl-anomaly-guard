import { chat, extractJSON, isConfigured } from "./llm.js";
export interface FraudResult {
  riskScore: number;
  level: "low" | "medium" | "high";
  reasons: string[];
  recommendation: "approve" | "review" | "block";
}

function ruleScore(amount: number, country: string): number {
  let s = 0;
  if (amount > 5000) s += 30;
  if (amount > 20000) s += 25;
  const highRisk = ["NG", "RU", "IR", "KP"];
  if (highRisk.includes(country.toUpperCase())) s += 40;
  return Math.min(s, 90);
}

export async function score(amount: number, country: string, merchant: string, currency?: string, history?: string): Promise<FraudResult> {
  const base = ruleScore(amount, country);
  let reasons: string[] = [];
  if (amount > 5000) reasons.push("High amount");
  if (["NG", "RU", "IR", "KP"].includes(country.toUpperCase())) reasons.push("High-risk jurisdiction");
  let level: FraudResult["level"] = base >= 60 ? "high" : base >= 30 ? "medium" : "low";
  let recommendation: FraudResult["recommendation"] = level === "high" ? "block" : level === "medium" ? "review" : "approve";
  if (isConfigured() && history) {
    const extra = await chat([
      { role: "system", content: "You are a fraud analyst. Given a transaction and history, list concise risk reasons." },
      { role: "user", content: `amount=${amount} ${currency || ""} country=${country} merchant=${merchant}\nhistory: ${history}` },
    ]);
    reasons.push(...extra.split("\n").map((x) => x.trim()).filter(Boolean).slice(0, 5));
  }
  return { riskScore: base, level, reasons, recommendation };
}

export async function run(args: any): Promise<any> {
  const result = await score(Number(args.amount), args.country, args.merchant, args.currency, args.history);
  return result;
}
