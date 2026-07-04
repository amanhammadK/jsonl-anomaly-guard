/**
 * Analyzes a transaction for fraud risk
 * @param {Object} args Arguments
 * @returns {Object} Result
 */
export function detectFraud({ transactionAmount, currency, merchantCountry, userCountry }) {
    let riskScore = 0;
    const flags = [];

    if (merchantCountry !== userCountry) {
        riskScore += 40;
        flags.push("Cross-border transaction");
    }

    if (transactionAmount > 10000) {
        riskScore += 30;
        flags.push("High transaction amount");
    }

    // Mock high-risk countries logic
    const highRiskCountries = ["XX", "YY"];
    if (highRiskCountries.includes(merchantCountry)) {
        riskScore += 50;
        flags.push("Merchant in high-risk country");
    }

    // Cap the risk score at 100
    riskScore = Math.min(riskScore, 100);

    let decision = "Approved";
    if (riskScore >= 80) decision = "Declined";
    else if (riskScore >= 50) decision = "Manual Review Required";

    return {
        transactionAmount,
        currency,
        riskScore,
        decision,
        flags
    };
}
