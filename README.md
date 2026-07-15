# Fraud Detection Agent

**LLM-powered transaction fraud detection MCP server** — analyzes single or batch transactions for fraud risk using AI. Returns risk score (0-100), recommended action (ALLOW/REVIEW/BLOCK), risk factors, confidence level, and detailed reasoning.

Sellable as a standalone MCP agent or integrated into payment/fintech workflows on [nxm.io](https://nxm.io). Supports OpenAI and any LLM backend via LiteLLM proxy.

---

## What It Does

| Capability | Description |
|-----------|-------------|
| Single Transaction Analysis | Analyzes one transaction across 10+ risk dimensions |
| Batch Analysis | Processes up to 100 transactions in a single call with summary statistics |
| Risk Factors | Evaluates amount anomalies, location mismatches, merchant category risk, velocity, new account activity, amount-to-average ratio |
| Risk Scoring | Returns 0-100 risk score with clear action thresholds (ALLOW ≤ 30, REVIEW 31-65, BLOCK ≥ 66) |
| Confidence Scoring | Each assessment includes a 0.0-1.0 confidence metric |
| Flags | Returns specific flags like HIGH_AMOUNT, CROSS_BORDER, NEW_CUSTOMER, VELOCITY for downstream automation |
| LiteLLM Compatible | Use any LLM backend (OpenAI, Anthropic, local models via LiteLLM proxy) |

---

## Architecture

```
User/MCP Client
      |
      v
   MCP Server (stdio)
      |
      v
   Handler (handleToolCall) ── Zod validation
      |
      +── detect_fraud ──────── Detector (detectFraud) ── OpenAI SDK / LiteLLM
      +── detect_fraud_batch ── Batch loop over transactions
```

Risk factors analyzed:
1. **Amount anomalies** — unusually high amounts vs customer average
2. **Location mismatches** — customer and merchant in different countries
3. **High-risk categories** — crypto, gambling, wire transfers, offshore financial services
4. **Velocity** — high number of transactions in short period
5. **New account activity** — accounts less than 30 days old
6. **Amount-to-average ratio** — unusually large compared to historical average

---

## Tools

### 1. `detect_fraud`

Analyze a single transaction for fraud risk.

**Input:**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `transactionId` | string | yes | Unique transaction ID |
| `amount` | number | yes | Transaction amount (must be positive) |
| `currency` | string | yes | Currency code (e.g. USD, EUR, BTC) |
| `merchantCategory` | string | yes | Merchant category (e.g. retail, crypto, gambling, wire_transfer) |
| `customerLocation` | string | yes | Customer's country/location |
| `merchantLocation` | string | yes | Merchant's country/location |
| `merchantId` | string | no | Merchant identifier |
| `merchantName` | string | no | Merchant name |
| `customerId` | string | no | Customer identifier |
| `timestamp` | string | no | Transaction timestamp (ISO 8601) |
| `ipAddress` | string | no | Customer IP address |
| `deviceFingerprint` | string | no | Device identifier |
| `previousTransactions` | number | no | Transactions by customer in last 24h |
| `averageAmount` | number | no | Customer's average transaction amount |
| `isNewCustomer` | boolean | no | Account less than 30 days old |

**Output:**

```json
{
  "transactionId": "TXN-001",
  "riskScore": 85,
  "recommendedAction": "BLOCK",
  "riskFactors": [
    "High-risk merchant category",
    "Country mismatch",
    "New customer with large transaction"
  ],
  "confidence": 0.92,
  "reasoning": "High amount to a crypto exchange in a different country from a new customer.",
  "flags": ["HIGH_AMOUNT", "CROSS_BORDER", "NEW_CUSTOMER"],
  "analyzedAt": "2026-07-15T10:30:00Z"
}
```

### 2. `detect_fraud_batch`

Analyze up to 100 transactions in batch.

**Output:**

```json
{
  "batchId": "batch_1712345678901",
  "totalTransactions": 50,
  "blocked": 3,
  "review": 7,
  "allowed": 40,
  "results": [ /* per-transaction results */ ]
}
```

---

## Installation

### Prerequisites

- Node.js 18+
- An OpenAI API key (or LiteLLM proxy URL)

### Setup

```bash
git clone https://github.com/amanhammadK/fraud-detection-agent.git
cd fraud-detection-agent
npm install
cp .env.example .env
# Edit .env and add your OPENAI_API_KEY
npm start
```

---

## Configuration

| Env Variable | Required | Default | Description |
|-------------|----------|---------|-------------|
| `OPENAI_API_KEY` | Yes* | — | OpenAI API key |
| `LITELLM_BASE_URL` | No | — | LiteLLM proxy URL |
| `LITELLM_API_KEY` | No* | — | LiteLLM API key |
| `LLM_MODEL` | No | `gpt-4o-mini` | Model name |

---

## Risk Thresholds

| Risk Score | Action | Description |
|-----------|--------|-------------|
| 0 - 30 | ALLOW | Low risk, process normally |
| 31 - 65 | REVIEW | Suspicious, needs manual review |
| 66 - 100 | BLOCK | High probability of fraud, decline |

---

## Use Cases

- **Fintech platforms** — Real-time transaction screening
- **Payment gateways** — Automated fraud prevention
- **Crypto exchanges** — Detect suspicious trading patterns
- **E-commerce** — Flag high-risk orders
- **Banking** — Supplement existing fraud detection models

---

## Pricing

Suggested marketplace price: **$45 - $100** (one-time or subscription via nxm.io)

---

## License

MIT
