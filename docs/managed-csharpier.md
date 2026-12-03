# Use an existing CSharpier installation

Codalume can use CSharpier 1.4.2 from an absolute, trusted PATH entry outside
the workspace. The apphost needs its compatible registered .NET runtime for
the host architecture. The pinned package includes .NET 10 and .NET 11 tool
targets. The .NET 10 path is used in the current native checks. The runtime
probe and managed formatter use the registered runtime without project-supplied
.NET environment overrides. [NuGet package](https://www.nuget.org/packages/CSharpier/1.4.2)
· [.NET runtime discovery](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-environment-variables#dotnet_root-dotnet_rootx86-dotnet_root_x86-dotnet_root_x64)

```sh
codalume setup . --tool csharpier --offline
codalume check . --language csharp --managed
codalume format . --language csharp --managed --diff
```

Project setup and unified analysis can also verify and reuse the local tool.
The passive `status` command looks for a trusted path and directs users to setup
for version and runtime verification. If setup cannot start CSharpier, check
that the installed runtime matches the apphost's target and architecture.
Codalume neither downloads .NET nor changes the global tool installation.
Both `.cs` and `.csx` use the existing native formatter configuration.
