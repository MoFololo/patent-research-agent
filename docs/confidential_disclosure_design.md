# Confidential disclosure boundary and prototype status

The dedicated local invention prototype implements separate local storage,
trusted SSH generation, immutable reviewed plans and capture-based leakage tests;
see [implementation and limits](local_prototype.md). The older public form and CLI
still accept only public/fictional input. Neither automatic rewriting nor user
approval certifies anonymization. The following is the broader design target;
production threat-model coverage remains incomplete.

1. **Trusted intake and storage.** Define approved machine, user accounts, disk
   permissions/encryption, retention and backup scope first. Raw invention text
   stays in a separate local confidential store; it must never enter public
   snapshots, URLs, telemetry or external search adapters. Self-hosted/shared GPU
   services need explicit trust and authorization, not merely a loopback tunnel.
2. **Candidate preparation.** An approved local model may propose generalized
   queries. Preserve raw input separately from proposals. Treat model output and
   retrieved documents as untrusted data; neither can initiate network requests.
   Unique combinations can disclose inventions even after names are removed.
3. **Review and consent.** Show every outbound query and receiving service,
   filters, relevant account and intended operation. Permit editing/removal.
   Approval binds a canonical payload hash, recipient, purpose and approval
   revision. Editing a query, recipient or filter invalidates that approval.
   Search results do not authorize follow-up queries or new recipients.
4. **Network enforcement.** A single outbound gateway accepts only an approved,
   immutable request envelope, never a raw invention object or model conversation.
   Verify the exact serialized payload and recipient immediately before sending.
   Disable redirects, unapproved proxy routes and arbitrary URL fetching. Separate
   model context from search transport types. Retry only the same approved bytes
   and recipient; otherwise require fresh review. No background auto-disclosure.
5. **Outputs and observability.** Logs/errors contain fixed categories and opaque
   operation IDs, not original text, generated prompts, URLs with queries or keys.
   Reports can contain confidential analysis only in the approved local store;
   public exports need their own review. Browser/referrer/cache behavior, crash
   dumps, exception chains and diagnostic tools belong in the threat model.
6. **Capture-based regression tests.** Inject unique canary secrets into original
   input, model instructions and source documents. Capture every HTTP method,
   destination, headers and body, including failure paths. Assert no request occurs
   before approval and that approved requests contain exactly approved bytes.
   Test edits invalidating consent; source/model prompt injection; redirects;
   retry after 429/timeouts; background queues; restart recovery; stale approvals;
   error serialization; logs; exports and report downloads. Network-denial tests
   should fail any uncaptured transport. Include positive tests for approved
   public queries and negative tests for canaries across all outbound surfaces.

These controls address disclosure authorization, not guaranteed semantic
anonymization. Domain review and explicit residual-risk acceptance remain necessary.
