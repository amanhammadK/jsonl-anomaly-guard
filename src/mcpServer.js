import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { fraudSchema } from "./schemas.js";
import { detectFraud } from "./detector.js";

/**
 * Sets up and returns the MCP Server instance
 * @returns {McpServer}
 */
export function setupServer() {
    const server = new McpServer({
        name: "fraud-detection-agent",
        version: "1.0.0"
    });

    server.tool(
        "detect_fraud",
        "Analyze a transaction to detect potential fraud",
        fraudSchema.shape,
        async (args) => {
            try {
                const result = detectFraud(args);
                return {
                    content: [
                        {
                            type: "text",
                            text: JSON.stringify(result, null, 2)
                        }
                    ]
                };
            } catch (err) {
                return {
                    content: [
                        {
                            type: "text",
                            text: `Detection failed: ${err.message}`
                        }
                    ],
                    isError: true
                };
            }
        }
    );

    return server;
}
