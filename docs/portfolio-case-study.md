# Portfolio text for sbolla.dev

**Card**

> **FHIR Chart Agent** · Side project · Healthcare
> An AI agent that reads the EHR through FHIR with SMART scopes and writes pre-visit briefs where every line cites the record it came from, and allergies, active medications and abnormal results are never left out.
> Stack: Python, FHIR R4, SMART on FHIR scopes, MCP SDK 2.x, Claude API, pytest safety gates, GitHub Actions
> Result: a scripted bad model made 10 realistic mistakes (stopped meds, altered lab value, "NKDA" from an empty list, obeying an injected note); the verifier removed all 10 and every critical item still reached the brief.

**Full case study**

- **Problem:** Chart summaries fail in specific, dangerous ways: stopped medications shown as current, allergies entered in error, "no records" read as "no allergies", and instructions hidden in free text.
- **What I built:** A governed FHIR layer (SMART v1/v2 and granular scopes, patient-context lock, audit with no identifiers), clinical status rules in code, a verifier that checks every line's citation, status, subject and numbers, and a safety floor that restores any critical item the model missed. The same governed tools are exposed as an MCP server.
- **How it ships:** Safety gates in CI on labeled synthetic patients; an HTTP FHIR client tested against a mock server with paging and a looping-server case; a scoping doc for a health-system pilot.
- **Bugs I caught in my own design:** A token without allergy access would have produced "No allergies recorded". Now it says "ALLERGIES NOT AVAILABLE". A labs-only token was denied all observations. Now it reads the categories it's granted.

**Interview story (30 seconds)**
"The most dangerous bug in this project was mine. If the token can't read allergies, the chart looks empty, and my safety floor would have written 'No allergies recorded'. 'We weren't allowed to look' had quietly become 'there's nothing there'. Now there's a test for it, and the brief says allergies are unavailable and to check the chart. That's the kind of failure FDEs have to find before a customer's clinicians do."
