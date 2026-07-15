import { z } from "zod";

export const detectFraudSchema = z.object({
    transactionId: z.string().min(1, "Transaction ID is required").describe("The unique ID of the transaction"),
    amount: z.number().positive("Amount must be positive").describe("The transaction amount"),
    currency: z.string().min(1, "Currency is required").describe("The transaction currency (e.g. USD, EUR, BTC)"),
    merchantId: z.string().optional().describe("The merchant identifier"),
    merchantCategory: z.string().describe("The merchant category (e.g. retail, crypto, gambling, wire_transfer)"),
    merchantName: z.string().optional().describe("The merchant name"),
    customerId: z.string().optional().describe("The customer identifier"),
    customerLocation: z.string().describe("The customer's country/location"),
    merchantLocation: z.string().describe("The merchant's country/location"),
    timestamp: z.string().optional().describe("Transaction timestamp (ISO 8601)"),
    ipAddress: z.string().optional().describe("Customer IP address"),
    deviceFingerprint: z.string().optional().describe("Device identifier or fingerprint"),
    previousTransactions: z.number().int().nonnegative().optional().describe("Number of previous transactions by this customer in the last 24h"),
    averageAmount: z.number().positive().optional().describe("Customer's average transaction amount"),
    isNewCustomer: z.boolean().optional().describe("Whether the customer account is less than 30 days old")
});

export const batchDetectFraudSchema = z.object({
    transactions: z.array(detectFraudSchema).min(1).max(100).describe("Batch of transactions to analyze"),
    batchId: z.string().optional().describe("Optional batch identifier for tracking")
});
