# Releases / 发行

[0.5.1 maintenance notes / 维护说明](docs/release-v0.5.1.md) · [0.5.0 migration / 迁移说明](docs/release-v0.5.0.md)

Sonovect is open source under Apache-2.0. Choose a [published release](https://github.com/talentshf/sonovect/releases) and verify its files against the attached `SHA256SUMS`. Use the client wheel, skill ZIP and source from the same version. A source checkout can be ahead of the latest release.

Sonovect 按 Apache-2.0 开源。请从[正式发行页](https://github.com/talentshf/sonovect/releases)选择版本，用随附的 `SHA256SUMS` 核对文件。客户端、技能和源码应选用同一版本。开发分支可能包含尚未发行的改动。

Container recipes build locally. Model weights are downloaded separately according to your selections; this release does not distribute prebuilt registry images or publish a package to PyPI. Follow [deployment](deploy/README.md) and [agent setup](docs/agent-setup.md).

容器按项目配方在本地构建，模型权重按选型另行下载；本版未发布公共镜像或 PyPI（Python软件包索引）软件包。请按[部署手册](deploy/README.md)和[智能体接入](docs/agent-setup.zh-CN.md)安装。

## Security / 安全反馈

Use [GitHub private vulnerability reporting](https://github.com/talentshf/sonovect/security/advisories/new) for sensitive security reports. See [SECURITY.md](SECURITY.md). Ordinary bugs and proposals belong in [Issues](https://github.com/talentshf/sonovect/issues); usage questions and deployment experiences belong in [Discussions](https://github.com/talentshf/sonovect/discussions).

安全问题通过 [GitHub 私密漏洞报告](https://github.com/talentshf/sonovect/security/advisories/new)提交；普通缺陷与建议使用问题区，使用交流与部署经验使用讨论区。欢迎按[贡献指南](CONTRIBUTING.md)参与。

## Scope / 范围

The product tree includes supported contracts, deployment recipes, dated reference results and the agent skill. It contains no private project-management records, previous development history, credentials, media or model weights. Chinese emotion remains experimental; public acted-label measurements do not establish reliable natural-dialogue recognition. Upstream model declarations remain available as component information.

当前产品、接口、部署说明、测试参考和技能随源码维护。私有管理记录、旧开发历史、凭据、媒体和权重不进入发行。中文情绪继续实验，各模型来源和上游声明按实保留。

[Release notes / 发行介绍](docs/release-v0.4.0.md) · [Scope / 发行范围](docs/release-readiness.md) · [Quality / 测试参考](docs/quality.md) · [Component sources / 组件来源](docs/model-licenses.md)

The original [v0.1.0 release](https://github.com/talentshf/sonovect/releases/tag/v0.1.0) and its tag remain unchanged.
