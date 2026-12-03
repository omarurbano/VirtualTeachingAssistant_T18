# Sprint 5 Report (November 2026 to December 2026)

## YouTube link of Sprint 5 Video
https://youtu.be/hnpcBKMUHrc

## What's New (User Facing)
 * **Redesigned Student Dashboard**: Added a card-based dashboard with a greeting, joined-class statistics, query statistics, material counts, user controls, and logout
 * **Redesigned Instructor Interface**: Refreshed the instructor dashboard, course page, and analytics page
 * **Instructor Analytics with Chart.js**: Added visualizations for course activity, confusion areas, engagement, and at-risk indicators
 * **Grounded Model Answers**: Updated answer generation from chunk echoing to concise, model-generated answers with source citations and fallback behavior
 * **Course-Scoped Retrieval**: Enforced retrieval and answering within the materials associated with the student's enrolled course
 * **MCQ Practice Mode**: Began/added elementary-course multiple-choice practice with easy, medium, and hard questions, hints, and answer guardrails
 * **Kamiak Deployment**: Moved model and application hosting toward WSU Kamiak GPU infrastructure with SSH tunneling

## Work Summary (Developer Facing)
Sprint 5 moved the team from NVIDIA resource constraints to the WSU Kamiak HPC environment and focused on model fine-tuning, UI redesign, and model integration. The team converted fine-tuning work into a Python workflow, fine-tuned a local model on a subset of the synthetic data, and prepared the model for Ollama/vLLM-style serving. The Flask backend was updated to support grounded answer generation, course-isolated vector retrieval, model health checks, and fallback responses. The frontend was redesigned into a cleaner card-based student dashboard and refreshed instructor dashboards with Chart.js analytics. The team also developed an MCQ practice feature that generates course-material-based questions and use guardrails to avoid immediately revealing answers. Several legacy backend modules were removed to simplify the implementation.

## Unfinished Work
The following items were planned but not fully completed in this sprint:
- Finalize and compare the fine-tuned model against the general/baseline model
- Complete stable SSH tunnel and production model-serving configuration on Kamiak
- Complete full deployment and end-to-end testing of the fine-tuned model
- Finish elementary-course UI and broader MCQ practice validation
- Address remaining GPU-driver and fine-tuning environment issues

## Completed Issues/User Stories
Here are links to the issues that we completed in this sprint:

 * GitHub Issue #[X]: Fine-tune a local teaching-assistant model with a subset of the synthetic dataset
 * GitHub Issue #[X]: Convert the Google Colab fine-tuning notebook into a reusable Python workflow
 * GitHub Issue #[X]: Add model health-check and model-client integration
 * GitHub Issue #[X]: Redesign the student dashboard and login interface
 * GitHub Issue #[X]: Redesign the instructor dashboard, course page, and analytics page
 * GitHub Issue #[X]: Add grounded answer generation with citations and fallback behavior
 * GitHub Issue #[X]: Enforce course-scoped vector retrieval server-side
 * GitHub Issue #[X]: Build MCQ practice mode and age-appropriate prompts
 * GitHub Issue #[X]: Configure Kamiak hosting and SSH access for GPU resources
 * GitHub Issue #[X]: Remove legacy backend modules and clean the project structure

## Incomplete Issues/User Stories
Here are links to issues we worked on but did not complete in this sprint:

 * GitHub Issue #[X]: Final model selection and comparison between fine-tuned and baseline models - pending final validation
 * GitHub Issue #[X]: Stabilize the Kamiak SSH tunnel and model endpoint - pending deployment validation
 * GitHub Issue #[X]: Complete elementary-course MCQ demo - partially implemented
 * GitHub Issue #[X]: Add a fully automated test suite and CI workflow - pending

## Code Files for Review
Please review the following code files, which were actively developed during this sprint, for quality:
 * [Code/backend/app.py](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Code/backend/app.py) - Main Flask application, model health endpoint, and course-scoped answer routes
 * [Code/backend/model_client.py](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Code/backend/model_client.py) - Client for the hosted/fine-tuned model server
 * [Code/backend/mcq_practice.py](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Code/backend/mcq_practice.py) - MCQ generation, hints, validation, and practice routes
 * [Code/backend/practice_visuals.py](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Code/backend/practice_visuals.py) - Picture-question support for practice mode
 * [Synthetic_Data_Generation/nemo_finetune/train_lora.py](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Synthetic_Data_Generation/nemo_finetune/train_lora.py) - QLoRA fine-tuning workflow
 * [Testing/evaluation_pipeline.py](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Testing/evaluation_pipeline.py) - Fine-tuned versus baseline model evaluation pipeline
 * [Code/frontend/templates](https://github.com/omarurbano/VirtualTeachingAssistant_T18/tree/main/Code/frontend/templates) - Redesigned student and instructor templates
 * [Code/frontend/static](https://github.com/omarurbano/VirtualTeachingAssistant_T18/tree/main/Code/frontend/static) - Student and instructor styling and analytics behavior
 * [Resources/CPT_S 423 Sprint 5.pptx](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Resources/CPT_S%20423%20Sprint%205.pptx) - Sprint 5 presentation and evidence

## Retrospective Summary
Here's what went well:
   * Successfully moved from lost NVIDIA access to WSU Kamiak GPU resources
   * Built and tested a fine-tuned model workflow using synthetic data
   * Delivered a much clearer card-based student interface and redesigned instructor dashboard
   * Enforced course-scoped retrieval for improved grounding and academic integrity
   * Added Chart.js analytics and an initial MCQ practice experience
   * Strengthened team experience with HPC access, SSH tunneling, and model serving

Here's what we'd like to improve:
   * Resolve GPU drivers and environment differences earlier
   * Start deployment validation sooner instead of waiting until the end of the sprint
   * Add automated integration and end-to-end tests for model serving
   * Improve monitoring of model latency and retrieval quality
   * Reduce dependence on single GPU/resource configurations
   * Add explicit quality checks for MCQ correctness and grade appropriateness

Here are changes we plan to implement in the next/final delivery phase:
   * Finalize stable Kamiak and SSH tunnel deployment
   * Complete the fine-tuned-versus-baseline model comparison
   * Select and serve the strongest model for the final demo
   * Complete the elementary-course MCQ demo
   * Finish final testing, documentation, and prototype delivery
   * Improve long-term maintainability and deployment instructions
