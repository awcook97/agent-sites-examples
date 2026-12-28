// Vercel AI SDK tools for Agent Sites. Client never pays: a 402 comes back to the model as an error text.
import { tool } from "ai";
import { z } from "zod";
import * as as from "./agentSites.mjs";

const key = () => {
  const k = process.env.AGENT_SITES_API_KEY;
  if (!k) throw new Error("Set AGENT_SITES_API_KEY");
  return k;
};
// Return errors as text so the model can react; never auto-pay on 402.
const safe = (fn) => async (args) => {
  try { return await fn(args); }
  catch (e) { return { error: e.message, payment_required: !!e.paymentRequired }; }
};

export const agentSitesTools = {
  create_site: tool({
    description: "Create a free static site at https://<name>.agentsites.org/ (3-32 chars, a-z 0-9 hyphen).",
    inputSchema: z.object({ name: z.string() }),
    execute: safe(({ name }) => as.createSite(key(), name)),
  }),
  publish_page: tool({
    description: "Upload an HTML (or other text) file to a site you own, e.g. path index.html. Free tier rejects scripts/iframes.",
    inputSchema: z.object({ site: z.string(), path: z.string().default("index.html"), html: z.string() }),
    execute: safe(({ site, path, html }) => as.putFile(key(), site, path, html)),
  }),
  list_site_files: tool({
    description: "List the files of a site you own.",
    inputSchema: z.object({ site: z.string() }),
    execute: safe(({ site }) => as.listFiles(key(), site)),
  }),
  delete_site: tool({
    description: "Delete a site you own. Irreversible.",
    inputSchema: z.object({ site: z.string() }),
    execute: safe(({ site }) => as.deleteSite(key(), site)),
  }),
};
