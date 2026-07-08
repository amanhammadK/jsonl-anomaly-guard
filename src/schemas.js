import { z } from "zod";

export const detectFraudSchema = z.object({
    transactionId: z.string().describe("The unique ID of the transaction"),
    amount: z.number().describe("The transaction amount"),
    currency: z.string().default("USD").describe("The transaction currency"),
    merchantCategory: z.string().describe("The category of the merchant"),
    customerLocation: z.string().describe("The geolocation of the customer"),
    merchantLocation: z.string().describe("The geolocation of the merchant")
});
