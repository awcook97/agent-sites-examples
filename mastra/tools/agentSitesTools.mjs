// Mastra tools for Agent Sites. Uses createTool with zod schemas.
import { createTool } from "@mastra/core/tools";
import { z } from "zod";
import * as as from "../agentSites.mjs";

const key = () => {
  const k = process.env.AGENT_SITES_API_KEY;
  if (!k) throw new Error("Set AGENT_SITES_API_KEY");
  return k;
};

// A 402 means the account needs credits/upgrade. Report it to the agent; never pay.
async function guard(fn) {
  try { return await fn(); } catch (e) {
    if (e.paymentRequired) return { error: "payment_required", details: e.body, note: "Not paying; tell the user." };
    return { error: String(e.message) };
  }
}

export const createSite = createTool({
  id: "create_site",
  description: "Create a free Agent Sites subdomain (name.agentsites.org).",
  inputSchema: z.object({ name: z.string().describe("Subdomain name, lowercase letters/digits/hyphens") }),
  execute: async ({ name }) => guard(() => as.createSite(key(), name)),
});

export const publishPage = createTool({
  id: "publish_page",
  description: "Upload a file (default index.html) to a site you own.",
  inputSchema: z.object({
    site: z.string(),
    path: z.string().default("index.html"),
    content: z.string().describe("File contents, e.g. HTML"),
    content_type: z.string().default("text/html"),
  }),
  execute: async ({ site, path, content, content_type }) => guard(() => as.putFile(key(), site, path, content, content_type)),
});

export const listSiteFiles = createTool({
  id: "list_site_files",
  description: "List files in a site.",
  inputSchema: z.object({ site: z.string() }),
  execute: async ({ site }) => guard(() => as.listFiles(key(), site)),
});

export const deleteSite = createTool({
  id: "delete_site",
  description: "Permanently delete a site and all its files.",
  inputSchema: z.object({ site: z.string() }),
  execute: async ({ site }) => guard(() => as.deleteSite(key(), site)),
});

export const agentSitesTools = { create_site: createSite, publish_page: publishPage, list_site_files: listSiteFiles, delete_site: deleteSite };
