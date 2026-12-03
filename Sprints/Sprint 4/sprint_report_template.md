# Sprint 4 Report (August 2026 to October 2026)

## YouTube link of Sprint 4 Video
https://www.youtube.com/watch?v=XXVKf5w2eDg

## What's New (User Facing)
 * **Synthetic Course Data Pipeline**: Added a repeatable pipeline that generates course-specific question-and-answer examples from instructor-provided materials
 * **Broader Topic Coverage**: Added synthetic questions for related untaught topics and prerequisite concepts to improve model coverage
 * **LoRA/QLoRA-Ready Dataset**: Produced a 5,000-record JSONL training dataset in the format needed for fine-tuning
 * **Elementary Course Dataset**: Curated 100 topics for Classes 3-5 and generated 50 examples per topic with age-appropriate responses and tags
 * **Dataset Validation**: Added deduplication, filtering, tag normalization, schema checks, and distribution checks

## Work Summary (Developer Facing)
Sprint 4 established the data-generation portion of the model-development pipeline. The team converted client-provided course materials into seed questions and responses, augmented those seeds into varied training examples, and generated synthetic material for additional prerequisite and foundational topics. A second track produced grade-level content for elementary courses using a grade 3-5 response prompt and source handbooks. The final datasets were checked for JSONL formatting, schema consistency, tags, duplicates, and quality. The team also prepared NVIDIA/WSU GPU workflows and generated LoRA/QLoRA-ready data for the model fine-tuning work planned in Sprint 5.

## Unfinished Work
The following items were planned but not fully completed in this sprint:
- QLoRA fine-tuning and model deployment, deferred to Sprint 5
- Full WSU Kamiak model-serving integration, due to GPU-access and environment setup constraints
- Additional runtime validation of large generated datasets in the final prototype

## Completed Issues/User Stories
Here are links to the issues that we completed in this sprint:

 * GitHub Issue #[X]: Build the synthetic data-generation pipeline
 * GitHub Issue #[X]: Generate seed question-and-answer pairs from course materials
 * GitHub Issue #[X]: Add synthetic questions for related untaught and prerequisite topics
 * GitHub Issue #[X]: Implement deduplication, filtering, and tag normalization
 * GitHub Issue #[X]: Generate and validate a 5,000-record LoRA/QLoRA-ready JSONL dataset
 * GitHub Issue #[X]: Create and validate the elementary course dataset
 * GitHub Issue #[X]: Add streaming writes, row logging, and resume/checkpoint behavior
 * GitHub Issue #[X]: Set up NVIDIA GPU and port-forwarding workflows for local generation

## Incomplete Issues/User Stories
Here are links to issues we worked on but did not complete in this sprint:

 * GitHub Issue #[X]: Complete fine-tuning of the domain model - moved to Sprint 5
 * GitHub Issue #[X]: Configure final GPU-serving environment - moved to Sprint 5

## Code Files for Review
Please review the following code files, which were actively developed during this sprint, for quality:
 * [Synthetic_Data_Generation/nemo_finetune/train_lora.py](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Synthetic_Data_Generation/nemo_finetune/train_lora.py) - QLoRA fine-tuning script and data conversion workflow
 * [Synthetic_Data_Generation/Synthetic_Data_Generation/output/training_chat.jsonl](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Synthetic_Data_Generation/Synthetic_Data_Generation/output/training_chat.jsonl) - Prepared conversational training data
 * [Synthetic_Data_Generation/Synthetic_Data_Generation/output/synthetic_data_100.jsonl](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Synthetic_Data_Generation/Synthetic_Data_Generation/output/synthetic_data_100.jsonl) - Elementary course synthetic dataset
 * [Resources/VTA_423_Sprint_4.pptx](https://github.com/omarurbano/VirtualTeachingAssistant_T18/blob/main/Resources/VTA_423_Sprint_4.pptx) - Sprint 4 presentation and evidence

## Retrospective Summary
Here's what went well:
   * Built a usable synthetic data-generation pipeline for multiple courses
   * Generated 5,000 LoRA/QLoRA-ready records
   * Improved coverage for related concepts and prerequisite material
   * Added validation for JSONL structure, tags, deduplicated examples, and dataset distribution
   * Used streaming writes and checkpoints to recover from long-running generation failures
   * Collaborated effectively on prompts and data-quality requirements

Here's what we'd like to improve:
   * Make generation prompts more precise to reduce repetitive or generic responses
   * Reduce generation time for large datasets
   * Improve automated validation and row-level quality reporting
   * Standardize generated schemas across course datasets
   * Obtain reliable GPU capacity earlier in the sprint

Here are changes we plan to implement in the next sprint:
   * Fine-tune a local domain model with the synthetic datasets
   * Move model development and serving from NVIDIA capacity to WSU Kamiak
   * Integrate the fine-tuned model with the existing VTA backend
   * Redesign the student and instructor interfaces
   * Add and demonstrate MCQ practice mode
   * Compare fine-tuned and baseline model responses
