class FraudDetectionAgent:
    def evaluate_transaction(self, amount: float, location: str, time: str) -> dict:
        is_fraud = amount > 5000 and location == "Unknown"
        return {
            "transaction_id": "TXN123",
            "fraud_probability": 0.95 if is_fraud else 0.05,
            "action": "Block" if is_fraud else "Allow"
        }

if __name__ == "__main__":
    agent = FraudDetectionAgent()
    print(agent.evaluate_transaction(6000.00, "Unknown", "03:00 AM"))
