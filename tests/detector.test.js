import { detectFraud } from "../src/detector.js";

describe("Detector Logic", () => {
    it("should flag high risk for cross-border and large amount", () => {
        const result = detectFraud({
            transactionAmount: 15000,
            currency: "USD",
            merchantCountry: "XX", // high risk + cross border
            userCountry: "US"
        });
        expect(result.riskScore).toBe(100);
        expect(result.decision).toBe("Declined");
    });
});
