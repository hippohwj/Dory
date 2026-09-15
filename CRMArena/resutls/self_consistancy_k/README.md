# Self-Consistency k Results

This folder contains the paper-ready self-consistency-k artifacts for the Qwen4B B2B experiment.

Data format reference:
https://peridot-flood-234.notion.site/Q-SQL-AWS-2bfe8bf30514801ba112f92ff20784e3

## Files

- `qwen4b_k50_b2b_self_consistency_accuracy.csv`: chart data in long format.
- `qwen4b_k50_b2b_self_consistency_accuracy.png`: raster figure for quick use.
- `qwen4b_k50_b2b_self_consistency_accuracy.svg`: vector figure for paper layout.

## CSV Schema

| Column | Description |
| --- | --- |
| `Task` | Task name shown in the figure legend. |
| `K (Candidates)` | Self-consistency candidate count k. |
| `Accuracy (%)` | Accuracy percentage with two decimal places. |
| `Correct` | Number of correctly answered tasks. |
| `Total` | Number of evaluated tasks. |

The figure uses three task series: `invalid_config`, `top_issue_identification`, and `monthly_trend_analysis`.
