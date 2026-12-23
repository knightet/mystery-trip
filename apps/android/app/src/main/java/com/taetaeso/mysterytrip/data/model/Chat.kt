package com.taetaeso.mysterytrip.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
enum class ChatRole { USER, GUIDE }

@Serializable
data class ChatTurn(val role: ChatRole, val text: String)

/** What the traveller says about the plan. The server passes it on to the AI and stores none of it. */
@Serializable
data class TripChatRequest(
    val message: String,
    /** The last turns before it, oldest first. */
    val history: List<ChatTurn> = emptyList(),
    /** To answer in. The trip itself keeps the language it was made in. */
    val lang: String? = null,
) {
    companion object {
        /** Of a message, and of each turn. As in the contract, like [MAX_TURNS]. */
        const val MAX_CHARS = 200
        const val MAX_TURNS = 4
    }
}

@Serializable
enum class ChatAnswer { PROPOSAL, ASK, CANNOT }

@Serializable
data class TripChatResponse(
    val kind: ChatAnswer,
    val message: String,
    /** Only with [ChatAnswer.PROPOSAL]. */
    val proposal: TripChange? = null,
)

@Serializable
enum class ChangeAction { SWAP, DROP }

/**
 * A change that still works out for the ride home. Nothing has changed until the traveller says so.
 *
 * @param seq the stop that is swapped or dropped
 * @param finishBefore when the last place would be left without the change
 * @param feeChange for one, in won. Less than 0 when it gets cheaper
 * @param name of the new place, only in a trip that shows its places from the start
 * @param category of the new place, unless the trip keeps that a secret too
 */
@Serializable
data class TripChange(
    @SerialName("change_id") val changeId: String,
    val action: ChangeAction,
    val seq: Int,
    @SerialName("stops_before") val stopsBefore: Int,
    @SerialName("stops_after") val stopsAfter: Int,
    @SerialName("finish_before") val finishBefore: ServerTime,
    @SerialName("finish_after") val finishAfter: ServerTime,
    @SerialName("leave_last_place_by") val leaveLastPlaceBy: ServerTime,
    @SerialName("fee_change") val feeChange: Int,
    @SerialName("expires_at") val expiresAt: ServerTime,
    val name: String? = null,
    val category: String? = null,
)
