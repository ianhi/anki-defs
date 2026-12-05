package com.ianhuntisaak.defs.core

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.serializer

/**
 * The name of an enum constant on the wire, read from its `@SerialName`, so an enum has one
 * spelling of each name for JSON, the database and messages.
 */
@OptIn(ExperimentalSerializationApi::class)
internal inline fun <reified E : Enum<E>> E.serialName(): String = serializer<E>().descriptor.getElementName(ordinal)
