# Fraud Detection Agent MCP Server

A professional-grade Model Context Protocol (MCP) server that analyzes transactions for potential fraud risk.

## Features

- **Automated Detection**: Evaluates transaction amounts and locations to flag cross-border transactions or high-risk countries.
- **Validation**: Strict schema validation using `zod`.
- **Testing**: Includes `jest` tests.
- **Code Quality**: Enforced via `eslint` and `prettier`.

## Tools

### `detect_fraud`
Analyze a transaction to detect potential fraud.

**Arguments:**
- `transactionAmount` (number): The amount of the transaction.
- `currency` (string): The 3-letter currency code.
- `merchantCountry` (string): The 2-letter country code of the merchant.
- `userCountry` (string): The 2-letter country code of the user.

## Usage with Claude Desktop

Add this to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "fraud-detection": {
      "command": "node",
      "args": [
        "E:/Projects/nxm-project75-state/fraud-detection-agent/index.js"
      ]
    }
  }
}
```

## Development

```bash
# Install dependencies
npm install

# Run tests
npm test

# Run linter
npm run lint

# Format code
npm run format
```
