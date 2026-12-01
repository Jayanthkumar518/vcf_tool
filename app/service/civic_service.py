import asyncio
import httpx

CIVIC_GRAPHQL_URL = "https://civicdb.org/api/graphql"

CIVIC_GENE_QUERY = """
query GeneClinicalSummary($symbol: String!) {
  gene(entrezSymbol: $symbol) {
    id
    name
    entrezId
    description
    variants(first: 10) {
      totalCount
      nodes {
        id
        name
        variantTypes {
          name
        }
        molecularProfiles(first: 5) {
          nodes {
            id
            name
            evidenceItems(first: 10) {
              totalCount
              nodes {
                id
                status
                evidenceType
                evidenceLevel
                significance
                disease {
                  name
                }
                therapies {
                  name
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


async def fetch_civic_gene_info(
    client: httpx.AsyncClient, symbol: str
) -> tuple[dict | None, str | None]:
    clean_symbol = symbol.strip().upper()
    try:
        resp = await client.post(
            CIVIC_GRAPHQL_URL,
            json={"query": CIVIC_GENE_QUERY, "variables": {"symbol": clean_symbol}},
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "VariantScope-VCF-Analyzer/1.0",
            },
            timeout=12.0,
        )
        if resp.status_code != 200:
            return None, f"CIViC API HTTP {resp.status_code} for '{clean_symbol}': {resp.text[:200]}"

        payload = resp.json()
        if payload.get("errors"):
            err_messages = "; ".join(e.get("message", "Unknown GraphQL error") for e in payload["errors"])
            return None, f"CIViC GraphQL Error for '{clean_symbol}': {err_messages}"

        gene_data = (payload.get("data") or {}).get("gene")
        if not gene_data:
            return (
                None,
                f"Gene '{clean_symbol}' was not found in CIViC. Use official HGNC symbols (e.g., BRCA1, BRCA2, TP53, BRAF, EGFR).",
            )

        curated_variants = []
        for v in (gene_data.get("variants") or {}).get("nodes", []):
            evidences = []
            for mp in (v.get("molecularProfiles") or {}).get("nodes", []):
                all_nodes = (mp.get("evidenceItems") or {}).get("nodes", [])
                accepted = [ev for ev in all_nodes if ev.get("status") == "ACCEPTED"]
                for ev in (accepted if accepted else all_nodes):
                    evidences.append({
                        "evidence_id": f"EID{ev['id']}",
                        "type": ev.get("evidenceType"),
                        "level": ev.get("evidenceLevel"),
                        "significance": ev.get("significance"),
                        "disease": (ev.get("disease") or {}).get("name", "N/A"),
                        "therapies": [t["name"] for t in ev.get("therapies", [])],
                    })

            curated_variants.append({
                "variant_id": f"VID{v['id']}",
                "name": v.get("name"),
                "types": [vt["name"] for vt in v.get("variantTypes", [])],
                "evidence": evidences,
            })

        return {
            "civic_gene_id": f"GID{gene_data['id']}",
            "symbol": gene_data["name"],
            "entrez_id": gene_data.get("entrezId"),
            "description": gene_data.get("description") or "No summary description in CIViC.",
            "total_civic_variants": (gene_data.get("variants") or {}).get("totalCount", 0),
            "civic_url": f"https://civicdb.org/links/gene/{gene_data['id']}",
            "top_curated_variants": curated_variants,
        }, None

    except httpx.TimeoutException:
        return None, f"CIViC API request timed out for '{clean_symbol}'."
    except httpx.RequestError as exc:
        return None, f"Network error connecting to CIViC API for '{clean_symbol}': {exc}"
    except Exception as exc:
        return None, f"Unexpected CIViC error for '{clean_symbol}': {exc}"


async def enrich_genes_with_civic(
    gene_list: list[str], max_genes: int = 8
) -> tuple[list[dict], list[str]]:
    if not gene_list:
        return [], []

    target_genes = gene_list[:max_genes]
    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*(fetch_civic_gene_info(client, g) for g in target_genes))

    interpretations, errors = [], []
    for data, err in results:
        if data is not None:
            interpretations.append(data)
        elif err is not None:
            errors.append(err)
    return interpretations, errors
async def enrich_top_genes(
    gene_list: list[str], max_genes: int = 8
) -> tuple[list[dict], list[str]]:
    """Alias for enrich_genes_with_civic called by vcf_handler and background tasks."""
    return await enrich_genes_with_civic(gene_list, max_genes=max_genes)
