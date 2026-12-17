Phase 1: Extracting root headings

From course.md, read the list of first-level headings (e.g., 6 to 10 chapters). Each one is a "root," and decomposition starts from it. If the tree has shallow and irrelevant branches, fix the headings here, because the quality of the entire graph starts at this point.

Phase 2: Recursive decomposition

For each topic, do the following:

Search for the topic title with embedding in book_chunks and retrieve 5 to 8 relevant chunks.
Use call_llm("decompose", ..., DecomposeOutput) with the chunks as reference to break the topic into 3 to 7 sub-concepts.
Any sub-concept that is_atomic is a leaf. The rest go through the same cycle again.
The depth cap is 4. A topic that is still not atomic at depth 4 is recorded as a forced atom with needs_review = true.

Two operational notes:

At this stage the final graph does not exist yet. Save the tree with temporary IDs in a JSON file (checkpoint). A stable node_id is only created during freeze.
Cache the result of every call (from events or a file). If an error occurs midway, you will not pay the cost and time for everything again.

Phase 3: Local prerequisites

After each decomposition, make only one call_llm("local_prereq", ..., LocalPrereqOutput) among the same children.

One subtle point: when two children are not yet atomic and A becomes a prerequisite of B, the actual edge must be between leaves. The proposed rule: the "output" leaves of A (leaves in A's subtree that nothing depends on) connect to the "input" leaves of B (leaves in B's subtree that have no internal prerequisite). Do this transformation in code, not with the LLM.

Phase 4: Metadata for each atom

For each leaf, retrieve the relevant chunks again and call call_llm("atom_meta", ..., AtomMetadata) to fill in: learning objective, time, difficulty, type, common misconceptions, and source_chunk_ids. If the model returns a chunk_id that is not in the database, reject it (the code must check).

Phase 5: Global pass for cross-branch edges

The tree only has edges between siblings. For the rest:

For each atom, build an embedding of "title + learning objective."
For each atom, find 10 to 20 similar atoms from other branches.
For each pair, get a CrossBranchVerdict: is X a prerequisite of Y? Ask the direction on both sides.
Keep only edges with confidence of at least 0.7 and record them with origin = 'cross_branch'.

Control cost with a cap on the number of candidates per atom.

Phase 6: Validation

These tasks all check the edges and are done in code (NetworkX):

Cycle detection with SCC. In each cycle, remove the edge with the lowest confidence.
Isolated node (with no incoming or outgoing edges). Either an edge is discovered or it is confirmed independent.
transitive_reduction to remove redundant edges.
Syllabus coverage: every heading has at least one atom, and every atom is connected to a heading.
Duplicate atoms with very close embeddings: merge or flag for review.
Prerequisite chain length over 8 levels: warning.

Phase 7: Human review

About one hour is enough for 50 nodes. Output the graph in a readable form (a CSV of nodes and a Mermaid diagram) and check these:

Is each atom really testable in about 10 minutes and with 2 to 3 questions?
Are important prerequisites missing? (A missing edge is less risky than an extra edge.)
Fix the needs_review nodes.
Manually add missing edges (origin = 'manual').

Phase 8: Freeze and publish

When review is complete:

For each node, build node_id from a hash of the normalized learning_objective and source_ref.
Insert the nodes and edges into the tables with graph_version = 1.
Set graph_versions.status to frozen.

From this moment the graph is immutable. Any correction after that is done only as a new version.

Phase 1 gate
The graph has no cycles.
Every syllabus heading has at least one node.
In manual review, fewer than 10% of nodes needed changes.
graph_v1 is frozen in the database.
Suggested coding order

Write five files in graph/: decompose.py, prereqs.py, cross_branch.py, validate.py, and freeze.py. Test each one separately and then chain them together. For 50 nodes, about 100 to 150 LLM calls are needed, which is a small cost.