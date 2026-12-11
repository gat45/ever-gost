# Bounded iterative research

Enable explicitly per run:

    python -m evergost run "Compare public research methods" --source https://arxiv.org/abs/2304.03442 --iterate

The normal explorer receives candidate public document links found in already
retrieved sources. It may choose up to two exact candidate links. The host checks
the selection, records its provenance and retrieves the documents. When the
first round adds documents and yields more candidates, a second exploration
can follow up. Engine, critic, optional revision, recheck and governance then
use the collected evidence. Model calls retain the existing budget and can be
resumed; the source budget is eight URLs overall, including the initial URLs.

Only read-only document links on supported public hosts are eligible. No
arbitrary URLs, new model-generated search queries, authentication, redirects,
device actions, shell execution or external posting. Private memory is not
transmitted to search providers by this follow-up mechanism. The existing
explicit --discover option submits the user's task as a search query and should
only be used with public-safe task text. Search results and links remain
unverified; source retrieval is not evidence that claims are true.

The host records chosen link, originating document, retrieved/failed status,
and checks cancellation and project objective changes. A fabricated link is
rejected before retrieval. Failed selected sources prevent an ACCEPT verdict.
If there are no eligible links, the ordinary workflow continues. This is
bounded document exploration, not independent general-purpose autonomous agents.
