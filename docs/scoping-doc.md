# Engagement scoping: pre-visit chart briefs for a health system

_How I'd scope this with a health system's clinical informatics and IT security teams in week one. The customer and bracketed numbers are placeholders for discovery data._

## Problem
Clinicians spend [X] minutes before each visit clicking through the chart. Summaries that miss an allergy or list a stopped medication are worse than none, so clinical leadership needs proof of safety before any pilot.

## Pilot scope
| In | Out (for now) |
|---|---|
| Read-only brief for [one clinic / specialty] | Writing back to the chart, orders, or diagnoses |
| Allergies, active problems and meds, abnormal results, [N] care-gap rules | Free-text note summarization beyond flags |
| SMART on FHIR app launched from the EHR | Population-level (bulk) access |

## Success criteria
- **Safety (gates):** 100% of active allergies, meds and abnormal results present; 0 inactive or erroneous records shown, on a labeled set of [N] de-identified charts reviewed by clinicians.
- **Efficiency:** pre-visit chart review from [baseline] to [target] minutes in a time-and-motion sample.
- **Trust:** ≥ [X]% of pilot clinicians rate the brief accurate; every reported error triaged within [N] days.

## Discovery questions
1. Which EHR and FHIR version, and does it support SMART v2 granular scopes?
2. Which data is unreliable locally (e.g. medication reconciliation lag, outside records)?
3. Which care gaps matter for this clinic's quality programs?
4. Model hosting and BAA: where may PHI be processed?
5. Who on the clinical side owns the labeled review set and error triage?

## Plan
| Week | Milestone |
|---|---|
| 1–2 | SMART app registration in the EHR sandbox; scopes agreed with security |
| 3 | Clinicians label [N] de-identified charts; safety gates wired into CI |
| 4–5 | Shadow mode: briefs generated and reviewed, not shown in workflow |
| 6 | Pilot in one clinic; weekly safety and adoption readout to the CMIO |
