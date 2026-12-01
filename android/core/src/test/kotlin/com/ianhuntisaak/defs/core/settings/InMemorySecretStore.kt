package com.ianhuntisaak.defs.core.settings

/** A [SecretStore] that keeps secrets in a map, for tests. */
class InMemorySecretStore : SecretStore {
    val values = mutableMapOf<SecretField, String>()

    override fun read(field: SecretField): String? = values[field]

    override fun write(field: SecretField, value: String?) {
        if (value == null) values.remove(field) else values[field] = value
    }
}
