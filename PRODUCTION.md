# fraud-detection-agent

AI agent for transaction fraud detection with rule-based and ML scoring

## Quick Start

```bash
npm install
cp .env.example .env
# Edit .env with your credentials
npm run dev
```

## Environment Variables

| Variable | Required |
|----------|----------|
| `OPENAI_API_KEY` | Required |

Copy `.env.example` to `.env` and fill in values.


## Tools

- **analyze_transaction** — Score a transaction for fraud risk
- **batch_analyze** — Analyze multiple transactions

## Docker

```bash
docker build -t fraud-detection-agent .
docker run -p 8080:8080 --env-file .env fraud-detection-agent
```

## Health Check

```bash
curl http://localhost:8080/health
```

## API

Connect via MCP protocol:
- **SSE endpoint:** `http://localhost:8080/sse`
- **Message endpoint:** `http://localhost:8080/message`

## License

MIT
