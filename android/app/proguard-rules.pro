# App-specific R8 rules. Keep this file limited to behavior R8 cannot infer.
#
# kotlinx.serialization's consumer rules retain @Serializable companions and generated
# serializers. Ktor CIO starts through a direct embeddedServer call, not a module named in a
# configuration file, and Ktor supplies its own rules. OkHttp, coroutines, AndroidX Startup and
# sqlite-bundled also supply consumer rules; no additional app keeps are required.

# Ktor's JVM debugger probe catches the absence of this Android-unavailable management class and
# reports that no debugger is connected.
-dontwarn java.lang.management.ManagementFactory

# This is the return type used by the same probe. Android does not provide it; the probe's failure
# handler covers that absence too.
-dontwarn java.lang.management.RuntimeMXBean
