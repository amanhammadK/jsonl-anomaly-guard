import { FraudDetectionServer } from "../src/mcpServer.js";

describe("FraudDetectionServer", () => {
    let serverInstance;

    beforeEach(() => {
        serverInstance = new FraudDetectionServer();
    });

    it("should initialize server", () => {
        expect(serverInstance.getServer()).toBeDefined();
    });
});
