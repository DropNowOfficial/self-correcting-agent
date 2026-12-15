# 第三方声明 / Third-Party Notices

本项目自身以 [MIT](LICENSE) 授权。下面列出 `pyproject.toml` 中实际引用的依赖，许可证信息核对自各自的官方来源
（PyPI 项目页 / Hugging Face 模型卡），核对日期 2026-12-15。

## 运行时依赖 / Runtime dependencies

**无。** `dependencies = []`，核心库只使用 Python 标准库。

## 可选依赖 / Optional dependencies

| 名称 | 用途 | 引用方式 | 许可证 | 来源 |
|------|------|----------|--------|------|
| [sentence-transformers](https://pypi.org/project/sentence-transformers/) | 可选语义嵌入 | `pip install "self-correcting-agent[embeddings]"`（`sentence-transformers>=2.2`） | Apache-2.0 | PyPI 元数据（核对版本 6.3.0） |
| [sentence-transformers/all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | `MiniLMEmbedder` 默认模型 | 首次使用时由 sentence-transformers 从 Hugging Face 下载 | Apache-2.0 | Hugging Face 模型卡 |

> **模型权重不随本仓库分发。** 仓库里没有任何模型文件；只有当你主动安装可选依赖并运行 `MiniLMEmbedder` 时，
> 权重才会由你的环境从 Hugging Face 下载，并受其模型卡上的许可证约束，由使用者自行遵守。
> sentence-transformers 自身还会带入传递依赖（如 PyTorch、Transformers 等），它们各有自己的许可证，请以其各自发布为准。
> 默认的离线 hashing 嵌入不需要以上任何内容。

## 开发 / 构建依赖 / Dev and build dependencies

这些不随包分发，仅用于测试与构建：

| 名称 | 用途 | 许可证 | 来源 |
|------|------|--------|------|
| [pytest](https://pypi.org/project/pytest/) | 测试（`dev` 额外依赖，`pytest>=7`） | MIT | PyPI 元数据（核对版本 9.2.0） |
| [setuptools](https://pypi.org/project/setuptools/) | 构建后端（`setuptools>=77`） | MIT | PyPI 元数据（核对版本 84.2.1） |

---

## English

This project is MIT-licensed. The table above lists every dependency referenced in `pyproject.toml`, with licenses
checked against PyPI metadata and the Hugging Face model card on 2026-12-15.

- **Runtime dependencies:** none (standard library only).
- **Optional:** `sentence-transformers` (Apache-2.0) and the `all-MiniLM-L6-v2` model (Apache-2.0, per its model card).
- **Dev/build:** `pytest` (MIT), `setuptools` (MIT).
- **Model weights are NOT bundled** with this repository. If you install the optional extra and use `MiniLMEmbedder`,
  the weights are downloaded by your environment from Hugging Face under the model's own license, which you are responsible for
  following. Transitive dependencies of sentence-transformers carry their own licenses.
