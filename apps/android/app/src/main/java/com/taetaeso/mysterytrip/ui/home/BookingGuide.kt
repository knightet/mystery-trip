package com.taetaeso.mysterytrip.ui.home

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import com.taetaeso.mysterytrip.R

/** A website where a ticket can be bought. The name is what the site calls itself. */
data class TicketSite(@param:StringRes val name: Int, val address: String)

/** One kind of ride, what to know about booking it, and where to book it. */
data class TicketKind(@param:StringRes val title: Int, @param:StringRes val body: Int, @param:DrawableRes val icon: Int, val sites: List<TicketSite> = emptyList())

/**
 * The same for every trip: which rides need a ticket bought ahead, and where.
 * Only the official sites, and no dates or hours from them, as those change.
 */
val TicketKinds = listOf(
    TicketKind(
        R.string.booking_train,
        R.string.booking_train_body,
        R.drawable.ic_train,
        listOf(TicketSite(R.string.booking_korail, "https://www.korail.com")),
    ),
    TicketKind(
        R.string.booking_express,
        R.string.booking_express_body,
        R.drawable.ic_bus,
        listOf(TicketSite(R.string.booking_kobus, "https://www.kobus.co.kr")),
    ),
    TicketKind(
        R.string.booking_intercity,
        R.string.booking_intercity_body,
        R.drawable.ic_bus,
        listOf(
            TicketSite(R.string.booking_txbus, "https://txbus.t-money.co.kr"),
            TicketSite(R.string.booking_bustago, "https://www.bustago.or.kr"),
        ),
    ),
    TicketKind(R.string.booking_local, R.string.booking_local_body, R.drawable.ic_subway),
)
