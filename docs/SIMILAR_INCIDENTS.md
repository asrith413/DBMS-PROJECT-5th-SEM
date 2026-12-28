# Similar Incidents

The Overview tab of an incident lists up to five incidents with the closest wording, so that an analyst can see whether something like it happened before and what was done. For finished cases it also shows how long they took and the last action taken.

## How it works

1. PostgreSQL returns the incidents that the user may open, up to the 500 most recent.
2. TF-IDF turns each incident's type, title and description into scores for pieces of words (3 to 5 letters). This lets "encrypt" match "encrypted".
3. Cosine similarity compares the open incident with each of the others.
4. Matches below 0.25 are dropped. The rest are sorted, and the most unusual shared words are shown as the reason.

This is text matching, not a trained prediction model. The incidents in the severity training data are used only to learn which wording is common. They never appear as matches.

The code is in [similarity_service.py](../backend/app/services/similarity_service.py), and the route is `GET /incidents/{incident_id}/similar`.

## Access control

- A user only gets matches they could open themselves. The `visible_incidents` filter follows the same rule as the `p_incidents_rbac` row-level security policy, so PostgreSQL enforces it a second time.
- Analysts also get finished cases they worked on, which the incident list leaves out.
- Reporters never receive the last action, because they cannot see investigation actions.

## Limits

- It compares wording, not meaning. Two reports of the same attack in completely different words will not match.
- There is no labelled set of "truly similar" incidents, so its accuracy has not been measured. The 0.25 cutoff was chosen by looking at how unrelated incidents score.
- It is calculated on every request. Comparing 1,000 incidents took about 2 seconds, which is why there is a limit of 500. For more data, store vectors in PostgreSQL with `pgvector` and an index.
