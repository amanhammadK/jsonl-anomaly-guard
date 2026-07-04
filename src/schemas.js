import { z } from "zod";

export const fraudSchema = z.object({
    transactionAmount: z.number().positive().describe("The amount of the transaction"),
    currency: z.string().length(3).describe("The 3-letter currency code"),
    merchantCountry: z.string().length(2).describe("The 2-letter country code of the merchant"),
    userCountry: z.string().length(2).describe("The 2-letter country code of the user")
});
