# 0.5.1 · Model file verification / 模型文件校验

When a model file is replaced with another file of the same size, its timestamps can appear unchanged. Earlier versions could reuse a successful verification in the same process. Sonovect now reads the file contents again on each verification. This can increase model loading time on slow storage. The model catalog, service API and task formats are unchanged.

模型文件被同长度内容改写时，文件系统记录的时间戳可能保持不变。旧版本在同一进程里可能沿用上一次的校验结果。现在每次校验都会重新读取文件内容。慢速存储上的模型加载可能耗时更长。模型目录、服务接口和任务格式保持不变。

Use the [0.5.0 migration guide](release-v0.5.0.md) for file permissions and job recovery. Keep the existing input policy and model storage. Rebuild the model workers from the selected revision. Updating the client alone leaves the server's verification code unchanged.

文件授权和任务恢复沿用 [0.5.0 迁移说明](release-v0.5.0.md)。保留现有输入策略和模型存储，按选定版本重新构建模型工作器。只更新客户端无法更新服务端的校验代码。
