// Auto-generated reproduction of the simulated Neo4j publish.

CREATE CONSTRAINT graph_version_unique IF NOT EXISTS FOR (g:GraphVersion) REQUIRE g.version IS UNIQUE;
CREATE CONSTRAINT atom_identity IF NOT EXISTS FOR (a:Atom) REQUIRE (a.node_id, a.graph_version) IS UNIQUE;
CREATE CONSTRAINT topic_identity IF NOT EXISTS FOR (t:Topic) REQUIRE (t.graph_version, t.title) IS UNIQUE;
CREATE CONSTRAINT course_unique IF NOT EXISTS FOR (c:Course) REQUIRE c.course_id IS UNIQUE;
CREATE CONSTRAINT section_identity IF NOT EXISTS FOR (s:Section) REQUIRE (s.graph_version, s.section_id) IS UNIQUE;
CREATE CONSTRAINT misconception_identity IF NOT EXISTS FOR (m:Misconception) REQUIRE (m.graph_version, m.misconception_id) IS UNIQUE;
CREATE CONSTRAINT source_chunk_unique IF NOT EXISTS FOR (c:SourceChunk) REQUIRE (c.graph_version, c.chunk_id) IS UNIQUE;
CREATE INDEX atom_version IF NOT EXISTS FOR (a:Atom) ON (a.graph_version);
CREATE INDEX topic_version IF NOT EXISTS FOR (t:Topic) ON (t.graph_version);
CREATE INDEX section_version IF NOT EXISTS FOR (s:Section) ON (s.graph_version);

MERGE (g:GraphVersion {version: 1})
ON CREATE SET g.status = 'draft', g.created_at = datetime(),
  g.course = 'pattern-lecture-2', g.kind = 'lecture_notes', g.notes = '';

UNWIND [{title: 'Lecture Summary'}] AS t
MERGE (tp:Topic {graph_version: 1, title: t.title})
MERGE (g)-[:HAS_TOPIC]->(tp);

UNWIND [{node_id: 'n_afdd9006abec032d83bf8b42', graph_version: 1, title: 'Linear Regression Basics', learning_objective: 'The learner can define linear regression as modeling the relationship between variables using the equation y = ax + b and identify examples of such relationships.', type: 'concept', difficulty_weight: 2, estimated_time_min: 8, needs_review: false, misconceptions: '[{"id": "linear_regression_always_perfect", "description": "Believing that linear regression always finds a perfect line that passes through every data point."}, {"id": "linear_regression_only_one_variable", "description": "Thinking that linear regression can only be applied when there is exactly one independent variable."}, {"id": "higher_degree_always_better", "description": "Assuming that increasing the polynomial degree always results in a better regression model."}]', source_ref: ['chunk_p9_9', 'chunk_p11_11', 'chunk_p6_6'], parent_topic: 'Lecture Summary'}, {node_id: 'n_f39a595a5a4b46d00ed252f0', graph_version: 1, title: 'Objective Function and Closed Form Solution', learning_objective: 'The learner can define the least squares objective function J(θ) and compute its closed-form solution θ* using the normal equation.', type: 'concept', difficulty_weight: 3, estimated_time_min: 8, needs_review: false, misconceptions: '[{"id": "closed_form_always_exists", "description": "Believing every objective function has a closed-form solution, when some require iterative methods like gradient descent."}, {"id": "objective_is_error", "description": "Confusing the objective function J(θ) with the individual error term hθ(X(j)) − y(j) rather than the sum of squared errors over all samples."}, {"id": "theta_star_meaning", "description": "Misunderstanding θ* = argmin J(θ) as the minimum value of J rather than the parameter vector that minimizes J."}]', source_ref: ['chunk_p17_17', 'chunk_p16_16', 'chunk_p21_21'], parent_topic: 'Lecture Summary'}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', graph_version: 1, title: 'Gradient Descent Method', learning_objective: 'The learner can update model parameters using the gradient descent rule θi = θi − α ∂/∂θi J(θ) to iteratively minimize an objective function when no closed-form solution exists.', type: 'concept', difficulty_weight: 3, estimated_time_min: 8, needs_review: false, misconceptions: '[{"id": "gradient_descent_always_converges", "description": "Gradient descent is guaranteed to find the global minimum for any objective function."}, {"id": "learning_rate_irrelevant", "description": "The choice of learning rate α does not affect convergence or stability of gradient descent."}, {"id": "gradient_descent_equals_closed_form", "description": "Gradient descent and the closed-form solution are interchangeable methods that always produce identical results."}]', source_ref: ['chunk_p21_21', 'chunk_p22_22', 'chunk_p23_23'], parent_topic: 'Lecture Summary'}, {node_id: 'n_c157da8ef6ffcd45ccef51f9', graph_version: 1, title: 'Model Complexity', learning_objective: 'The learner can explain how increasing polynomial degree and parameter count affects model fit, distinguishing underfitting from overfitting.', type: 'concept', difficulty_weight: 3, estimated_time_min: 8, needs_review: false, misconceptions: '[{"id": "more_parameters_always_better", "description": "Believing that adding more polynomial terms always improves model performance on unseen data."}, {"id": "underfit_means_no_fit", "description": "Thinking underfitting means the model fails to fit the training data at all, rather than being too simple to capture the underlying trend."}, {"id": "overfit_only_high_degree", "description": "Assuming overfitting only occurs with very high-degree polynomials and not with moderately complex models relative to data size."}]', source_ref: ['chunk_p25_25', 'chunk_p26_26'], parent_topic: 'Lecture Summary'}, {node_id: 'n_3cd61399013fa58565d92c62', graph_version: 1, title: 'Locally Weighted Linear Regression', learning_objective: 'The learner can explain how locally weighted linear regression assigns higher weights to training points closer to a query point to fit a local linear model for continuous output prediction.', type: 'concept', difficulty_weight: 3, estimated_time_min: 8, needs_review: false, misconceptions: '[{"id": "global_model_retention", "description": "Believing the local model built for a query point is retained and used globally for future predictions."}, {"id": "equal_weighting", "description": "Assuming all training samples contribute equally to the prediction regardless of their distance from the query point."}, {"id": "parametric_assumption", "description": "Mistaking locally weighted regression for a parametric method that learns a single fixed set of parameters for the entire dataset."}]', source_ref: ['chunk_p27_27', 'chunk_p28_28'], parent_topic: 'Lecture Summary'}, {node_id: 'n_9109050f1a1f30547b6c136f', graph_version: 1, title: 'Probabilistic Interpretation of Least Squares', learning_objective: 'The learner can derive the likelihood function for linear regression under Gaussian i.i.d. noise and explain why its maximization yields the same solution as ordinary least squares.', type: 'concept', difficulty_weight: 3, estimated_time_min: 8, needs_review: false, misconceptions: '[{"id": "least_squares_requires_gaussian_noise", "description": "Believing that least squares estimation is only valid when noise is Gaussian, whereas Gaussian noise is required for the maximum likelihood equivalence, not for least squares itself."}, {"id": "noise_not_iid", "description": "Assuming the noise terms can be correlated or non-identically distributed when deriving the likelihood as a product of individual Gaussian probabilities."}, {"id": "different_solutions", "description": "Thinking the probabilistic maximum likelihood solution and the algebraic least squares solution produce different parameter estimates."}]', source_ref: ['chunk_p33_33', 'chunk_p35_35'], parent_topic: 'Lecture Summary'}] AS a
MERGE (n:Atom {node_id: a.node_id, graph_version: a.graph_version})
SET n.title = a.title, n.learning_objective = a.learning_objective,
    n.type = a.type, n.difficulty_weight = a.difficulty_weight,
    n.estimated_time_min = a.estimated_time_min, n.needs_review = a.needs_review,
    n.misconceptions = a.misconceptions, n.source_ref = a.source_ref,
    n.parent_topic = a.parent_topic
WITH n
MATCH (t:Topic {graph_version: n.graph_version, title: n.parent_topic})
MERGE (n)-[:IN_TOPIC]->(t);

UNWIND [{graph_version: 1, from_id: 'n_afdd9006abec032d83bf8b42', to_id: 'n_c157da8ef6ffcd45ccef51f9', confidence: 0.9, weight: 0.9, rationale: 'Analysis of polynomial degree effects on model fit requires understanding the linear regression model and polynomial curve fitting examples.', origin: 'local'}, {graph_version: 1, from_id: 'n_afdd9006abec032d83bf8b42', to_id: 'n_f39a595a5a4b46d00ed252f0', confidence: 0.95, weight: 0.95, rationale: 'The least squares objective function and normal equation are defined specifically for the linear regression model introduced in the basics.', origin: 'local'}, {graph_version: 1, from_id: 'n_c157da8ef6ffcd45ccef51f9', to_id: 'n_3cd61399013fa58565d92c62', confidence: 0.6, weight: 0.6, rationale: 'Understanding model complexity and overfitting provides context for why locally weighted regression, a non-parametric approach, is used to fit data without global polynomial degree constraints.', origin: 'local'}, {graph_version: 1, from_id: 'n_f39a595a5a4b46d00ed252f0', to_id: 'n_9109050f1a1f30547b6c136f', confidence: 0.9, weight: 0.9, rationale: 'The probabilistic interpretation derives least squares as maximum likelihood estimation under Gaussian noise, directly building on the least squares objective function.', origin: 'local'}, {graph_version: 1, from_id: 'n_f39a595a5a4b46d00ed252f0', to_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', confidence: 0.85, weight: 0.85, rationale: 'Gradient descent is introduced as an iterative alternative to the closed-form solution for minimizing the same objective function.', origin: 'local'}] AS e
MATCH (u:Atom {node_id: e.from_id, graph_version: e.graph_version})
MATCH (v:Atom {node_id: e.to_id, graph_version: e.graph_version})
MERGE (u)-[r:PREREQUISITE_OF]->(v)
SET r.confidence = e.confidence, r.weight = e.weight,
    r.rationale = e.rationale, r.origin = e.origin;

MERGE (c:Course {course_id: 'pattern-lecture-2'})
SET c.name = 'pattern-lecture-2', c.kind = 'lecture_notes', c.schema_version = '2.0'
WITH c MATCH (g:GraphVersion {version: 1})
SET g.course_id = c.course_id, g.schema_version = '2.0'
MERGE (c)-[:HAS_VERSION]->(g);

UNWIND [{graph_version: 1, title: 'Lecture Summary', order: 0, summary: '', atom_count: 6, total_time_min: 48, avg_difficulty: 2.83}] AS t
MATCH (tp:Topic {graph_version: 1, title: t.title})
SET tp.order = t.order, tp.summary = t.summary, tp.atom_count = t.atom_count,
    tp.total_time_min = t.total_time_min, tp.avg_difficulty = t.avg_difficulty
WITH tp MATCH (c:Course {course_id: 'pattern-lecture-2'})
MERGE (c)-[:HAS_TOPIC]->(tp);

UNWIND [] AS s
MERGE (sec:Section {graph_version: 1, section_id: s.section_id})
SET sec.title = s.title, sec.root = s.root, sec.depth = s.depth,
    sec.order = s.order, sec.summary = s.summary, sec.atom_count = s.atom_count,
    sec.total_time_min = s.total_time_min, sec.avg_difficulty = s.avg_difficulty
WITH sec, s MATCH (tp:Topic {graph_version: 1, title: s.root})
MERGE (tp)-[:HAS_SECTION]->(sec);

UNWIND [] AS l
MATCH (parent:Section {graph_version: 1, section_id: l.parent_id})
MATCH (child:Section {graph_version: 1, section_id: l.child_id})
MERGE (parent)-[:HAS_SECTION]->(child);

UNWIND [{node_id: 'n_afdd9006abec032d83bf8b42', topic_title: 'Lecture Summary'}, {node_id: 'n_f39a595a5a4b46d00ed252f0', topic_title: 'Lecture Summary'}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', topic_title: 'Lecture Summary'}, {node_id: 'n_c157da8ef6ffcd45ccef51f9', topic_title: 'Lecture Summary'}, {node_id: 'n_3cd61399013fa58565d92c62', topic_title: 'Lecture Summary'}, {node_id: 'n_9109050f1a1f30547b6c136f', topic_title: 'Lecture Summary'}] AS p
MATCH (a:Atom {node_id: p.node_id, graph_version: 1})
MATCH (tp:Topic {graph_version: 1, title: p.topic_title})
MERGE (a)-[:PART_OF]->(tp);

UNWIND [] AS p
MATCH (a:Atom {node_id: p.node_id, graph_version: 1})
MATCH (sec:Section {graph_version: 1, section_id: p.section_id})
MERGE (a)-[:PART_OF]->(sec);

UNWIND [{node_id: 'n_afdd9006abec032d83bf8b42', graph_version: 1, in_degree: 0, out_degree: 2, learning_stage: 0, is_foundational: true, is_terminal: false, related_degree: 0, chunk_count: 3}, {node_id: 'n_f39a595a5a4b46d00ed252f0', graph_version: 1, in_degree: 1, out_degree: 2, learning_stage: 1, is_foundational: false, is_terminal: false, related_degree: 0, chunk_count: 3}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', graph_version: 1, in_degree: 1, out_degree: 0, learning_stage: 2, is_foundational: false, is_terminal: true, related_degree: 0, chunk_count: 3}, {node_id: 'n_c157da8ef6ffcd45ccef51f9', graph_version: 1, in_degree: 1, out_degree: 1, learning_stage: 1, is_foundational: false, is_terminal: false, related_degree: 0, chunk_count: 2}, {node_id: 'n_3cd61399013fa58565d92c62', graph_version: 1, in_degree: 1, out_degree: 0, learning_stage: 2, is_foundational: false, is_terminal: true, related_degree: 0, chunk_count: 2}, {node_id: 'n_9109050f1a1f30547b6c136f', graph_version: 1, in_degree: 1, out_degree: 0, learning_stage: 2, is_foundational: false, is_terminal: true, related_degree: 0, chunk_count: 2}] AS a
MATCH (n:Atom {node_id: a.node_id, graph_version: 1})
SET n.in_degree = a.in_degree, n.out_degree = a.out_degree,
    n.learning_stage = a.learning_stage, n.is_foundational = a.is_foundational,
    n.is_terminal = a.is_terminal, n.related_degree = a.related_degree,
    n.chunk_count = a.chunk_count;

UNWIND [] AS e
MATCH (u:Atom {node_id: e.from_id, graph_version: 1})
MATCH (v:Atom {node_id: e.to_id, graph_version: 1})
MERGE (u)-[r:RELATED_TO]->(v)
SET r.score = e.score, r.reason = e.reason, r.symmetric = true;

UNWIND [] AS e
MATCH (u:Atom {node_id: e.from_id, graph_version: 1})
MATCH (v:Atom {node_id: e.to_id, graph_version: 1})
MERGE (u)-[r:CONTRASTS_WITH]->(v)
SET r.score = e.score, r.reason = e.reason;

UNWIND [{graph_version: 1, chunk_id: 'chunk_p11_11', page: 11}, {graph_version: 1, chunk_id: 'chunk_p16_16', page: 16}, {graph_version: 1, chunk_id: 'chunk_p17_17', page: 17}, {graph_version: 1, chunk_id: 'chunk_p21_21', page: 21}, {graph_version: 1, chunk_id: 'chunk_p22_22', page: 22}, {graph_version: 1, chunk_id: 'chunk_p23_23', page: 23}, {graph_version: 1, chunk_id: 'chunk_p25_25', page: 25}, {graph_version: 1, chunk_id: 'chunk_p26_26', page: 26}, {graph_version: 1, chunk_id: 'chunk_p27_27', page: 27}, {graph_version: 1, chunk_id: 'chunk_p28_28', page: 28}, {graph_version: 1, chunk_id: 'chunk_p33_33', page: 33}, {graph_version: 1, chunk_id: 'chunk_p35_35', page: 35}, {graph_version: 1, chunk_id: 'chunk_p6_6', page: 6}, {graph_version: 1, chunk_id: 'chunk_p9_9', page: 9}] AS c
MERGE (sc:SourceChunk {graph_version: 1, chunk_id: c.chunk_id})
SET sc.page = coalesce(c.page, sc.page);

UNWIND [{node_id: 'n_3cd61399013fa58565d92c62', chunk_id: 'chunk_p27_27'}, {node_id: 'n_3cd61399013fa58565d92c62', chunk_id: 'chunk_p28_28'}, {node_id: 'n_9109050f1a1f30547b6c136f', chunk_id: 'chunk_p33_33'}, {node_id: 'n_9109050f1a1f30547b6c136f', chunk_id: 'chunk_p35_35'}, {node_id: 'n_afdd9006abec032d83bf8b42', chunk_id: 'chunk_p11_11'}, {node_id: 'n_afdd9006abec032d83bf8b42', chunk_id: 'chunk_p6_6'}, {node_id: 'n_afdd9006abec032d83bf8b42', chunk_id: 'chunk_p9_9'}, {node_id: 'n_c157da8ef6ffcd45ccef51f9', chunk_id: 'chunk_p25_25'}, {node_id: 'n_c157da8ef6ffcd45ccef51f9', chunk_id: 'chunk_p26_26'}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', chunk_id: 'chunk_p21_21'}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', chunk_id: 'chunk_p22_22'}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', chunk_id: 'chunk_p23_23'}, {node_id: 'n_f39a595a5a4b46d00ed252f0', chunk_id: 'chunk_p16_16'}, {node_id: 'n_f39a595a5a4b46d00ed252f0', chunk_id: 'chunk_p17_17'}, {node_id: 'n_f39a595a5a4b46d00ed252f0', chunk_id: 'chunk_p21_21'}] AS g
MATCH (a:Atom {node_id: g.node_id, graph_version: 1})
MATCH (sc:SourceChunk {graph_version: 1, chunk_id: g.chunk_id})
MERGE (a)-[:GROUNDED_IN]->(sc);

UNWIND [{graph_version: 1, misconception_id: 'closed_form_always_exists', description: 'Believing every objective function has a closed-form solution, when some require iterative methods like gradient descent.'}, {graph_version: 1, misconception_id: 'different_solutions', description: 'Thinking the probabilistic maximum likelihood solution and the algebraic least squares solution produce different parameter estimates.'}, {graph_version: 1, misconception_id: 'equal_weighting', description: 'Assuming all training samples contribute equally to the prediction regardless of their distance from the query point.'}, {graph_version: 1, misconception_id: 'global_model_retention', description: 'Believing the local model built for a query point is retained and used globally for future predictions.'}, {graph_version: 1, misconception_id: 'gradient_descent_always_converges', description: 'Gradient descent is guaranteed to find the global minimum for any objective function.'}, {graph_version: 1, misconception_id: 'gradient_descent_equals_closed_form', description: 'Gradient descent and the closed-form solution are interchangeable methods that always produce identical results.'}, {graph_version: 1, misconception_id: 'higher_degree_always_better', description: 'Assuming that increasing the polynomial degree always results in a better regression model.'}, {graph_version: 1, misconception_id: 'learning_rate_irrelevant', description: 'The choice of learning rate α does not affect convergence or stability of gradient descent.'}, {graph_version: 1, misconception_id: 'least_squares_requires_gaussian_noise', description: 'Believing that least squares estimation is only valid when noise is Gaussian, whereas Gaussian noise is required for the maximum likelihood equivalence, not for least squares itself.'}, {graph_version: 1, misconception_id: 'linear_regression_always_perfect', description: 'Believing that linear regression always finds a perfect line that passes through every data point.'}, {graph_version: 1, misconception_id: 'linear_regression_only_one_variable', description: 'Thinking that linear regression can only be applied when there is exactly one independent variable.'}, {graph_version: 1, misconception_id: 'more_parameters_always_better', description: 'Believing that adding more polynomial terms always improves model performance on unseen data.'}, {graph_version: 1, misconception_id: 'noise_not_iid', description: 'Assuming the noise terms can be correlated or non-identically distributed when deriving the likelihood as a product of individual Gaussian probabilities.'}, {graph_version: 1, misconception_id: 'objective_is_error', description: 'Confusing the objective function J(θ) with the individual error term hθ(X(j)) − y(j) rather than the sum of squared errors over all samples.'}, {graph_version: 1, misconception_id: 'overfit_only_high_degree', description: 'Assuming overfitting only occurs with very high-degree polynomials and not with moderately complex models relative to data size.'}, {graph_version: 1, misconception_id: 'parametric_assumption', description: 'Mistaking locally weighted regression for a parametric method that learns a single fixed set of parameters for the entire dataset.'}, {graph_version: 1, misconception_id: 'theta_star_meaning', description: 'Misunderstanding θ* = argmin J(θ) as the minimum value of J rather than the parameter vector that minimizes J.'}, {graph_version: 1, misconception_id: 'underfit_means_no_fit', description: 'Thinking underfitting means the model fails to fit the training data at all, rather than being too simple to capture the underlying trend.'}] AS m
MERGE (mc:Misconception {graph_version: 1, misconception_id: m.misconception_id})
SET mc.description = m.description;

UNWIND [{node_id: 'n_3cd61399013fa58565d92c62', misconception_id: 'equal_weighting'}, {node_id: 'n_3cd61399013fa58565d92c62', misconception_id: 'global_model_retention'}, {node_id: 'n_3cd61399013fa58565d92c62', misconception_id: 'parametric_assumption'}, {node_id: 'n_9109050f1a1f30547b6c136f', misconception_id: 'different_solutions'}, {node_id: 'n_9109050f1a1f30547b6c136f', misconception_id: 'least_squares_requires_gaussian_noise'}, {node_id: 'n_9109050f1a1f30547b6c136f', misconception_id: 'noise_not_iid'}, {node_id: 'n_afdd9006abec032d83bf8b42', misconception_id: 'higher_degree_always_better'}, {node_id: 'n_afdd9006abec032d83bf8b42', misconception_id: 'linear_regression_always_perfect'}, {node_id: 'n_afdd9006abec032d83bf8b42', misconception_id: 'linear_regression_only_one_variable'}, {node_id: 'n_c157da8ef6ffcd45ccef51f9', misconception_id: 'more_parameters_always_better'}, {node_id: 'n_c157da8ef6ffcd45ccef51f9', misconception_id: 'overfit_only_high_degree'}, {node_id: 'n_c157da8ef6ffcd45ccef51f9', misconception_id: 'underfit_means_no_fit'}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', misconception_id: 'gradient_descent_always_converges'}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', misconception_id: 'gradient_descent_equals_closed_form'}, {node_id: 'n_e2ccbf2d7b9bb33d9bae9ee2', misconception_id: 'learning_rate_irrelevant'}, {node_id: 'n_f39a595a5a4b46d00ed252f0', misconception_id: 'closed_form_always_exists'}, {node_id: 'n_f39a595a5a4b46d00ed252f0', misconception_id: 'objective_is_error'}, {node_id: 'n_f39a595a5a4b46d00ed252f0', misconception_id: 'theta_star_meaning'}] AS h
MATCH (a:Atom {node_id: h.node_id, graph_version: 1})
MATCH (mc:Misconception {graph_version: 1, misconception_id: h.misconception_id})
MERGE (a)-[:HAS_MISCONCEPTION]->(mc);

MATCH (g:GraphVersion {version: 1})
SET g.schema_version = '2.0',
    g.n_atoms = 6, g.n_topics = 1, g.n_sections = 0, g.n_prerequisite_edges = 5, g.n_related_edges = 0, g.n_contrast_edges = 0, g.n_misconceptions = 18, g.n_source_chunks = 14, g.n_foundational = 1, g.n_terminal = 3, g.max_learning_stage = 2;

MATCH (g:GraphVersion {version: 1})
SET g.status = 'frozen', g.frozen_at = datetime();
