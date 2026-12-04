# BoolQ validation subset

`boolq_validation_64.json` contains 64 examples from Google's BoolQ validation
split: the first 32 `yes` and first 32 `no` records by source row index. Each
prompt combines the original passage and question with the same labels. The
JSON records the source revision and a SHA-256 fingerprint of the selected
cases so the evaluation set stays fixed across deployments.

Source: [Google BoolQ dataset](https://huggingface.co/datasets/google/boolq),
revision `35b264d03638db9f4ce671b711558bf7ff0f80d5`.

BoolQ authors: Christopher Clark, Kenton Lee, Ming-Wei Chang, Tom Kwiatkowski,
Michael Collins, and Kristina Toutanova, *BoolQ: Exploring the Surprising
Difficulty of Natural Yes/No Questions* (NAACL 2019).

The source dataset is licensed under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
This bundled selection and prompt formatting are adaptations under the same
license.
