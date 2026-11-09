import json
import unittest
from typing import Any, cast
from urllib.request import Request

from gramix import (
    ADVERTISEMENT_AMOUNT_BELOW_MINIMUM_TWENTY,
    ApiError,
    GramixClient,
    InvalidResponseError,
    parse_webhook_event,
)

ADS_ACCOUNT_ID = "0a30XEfiw4DJ3GUCaVpgcQr71-_zjpIVzevDuJ9DCB6kCEwof3pVjNXEmlUoOECl"


def sample_order() -> dict[str, Any]:
    return {
        "id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
        "type": "stars",
        "method": "api",
        "currency": "usd",
        "amount": "1.5500",
        "status": "completed",
        "processingStatus": "completed_fragment_purchase",
        "recipientName": "telegram_user",
        "extraData": {"quantityCoins": 100},
        "transactionHash": None,
        "idempotencyKey": "stars_test_0001",
        "createdAt": "2026-07-16T12:00:00.000Z",
    }


class ClientTests(unittest.TestCase):
    def test_purchase_stars_builds_documented_request(self) -> None:
        calls: list[tuple[Request, float]] = []

        def transport(request: Request, timeout: float) -> tuple[int, bytes]:
            calls.append((request, timeout))
            return 201, json.dumps(
                {
                    "statusCode": 201,
                    "data": {
                        "orderId": "7ba77616-7706-4215-9e6f-b6c67e4df292",
                        "status": "processing",
                        "idempotencyKey": "stars_test_0001",
                    },
                }
            ).encode()

        client = GramixClient(
            "test-key",
            base_url="https://example.test/api/v1",
            timeout=5,
            transport=transport,
        )
        result = client.purchase_stars("telegram_user", "usdt", 500, "stars_test_0001")

        request, timeout = calls[0]
        self.assertEqual(result["status"], "processing")
        self.assertEqual(request.full_url, "https://example.test/api/v1/purchase/stars")
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.get_header("Idempotency-key"), "stars_test_0001")
        self.assertIsInstance(request.data, bytes)
        request_data = cast(bytes, request.data)
        self.assertEqual(json.loads(request_data)["stars"], 500)
        self.assertEqual(timeout, 5)

    def test_gram_rejects_invalid_amounts_before_transport(self) -> None:
        def transport(request: Request, timeout: float) -> tuple[int, bytes]:
            self.fail("Invalid purchase must not reach the API")

        client = GramixClient("test-key", transport=transport)
        for amount in (0, 10001, True, 2.5, 2.0, float("nan"), float("inf"), "2"):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                client.purchase_gram(
                    "telegram_user", "gram", cast(Any, amount), "gram_test_0001"
                )

    def test_gram_rejects_usdt_before_transport(self) -> None:
        def transport(request: Request, timeout: float) -> tuple[int, bytes]:
            self.fail("Invalid currency must not reach the API")

        with self.assertRaises(ValueError):
            GramixClient("test-key", transport=transport).purchase_gram(
                "telegram_user", cast(Any, "usdt"), 2, "gram_test_0001"
            )

    def test_premium_rejects_float_duration_before_transport(self) -> None:
        def transport(request: Request, timeout: float) -> tuple[int, bytes]:
            self.fail("Invalid duration must not reach the API")

        with self.assertRaises(ValueError):
            GramixClient("test-key", transport=transport).purchase_premium(
                "telegram_user", "gram", cast(Any, 6.0), "premium_test_0001"
            )

    def test_api_error_preserves_diagnostics(self) -> None:
        raw_body = b'{"statusCode":403,"message":"Insufficient balance"}'

        def transport(_: Request, __: float) -> tuple[int, bytes]:
            return 403, raw_body

        client = GramixClient("test-key", transport=transport)
        with self.assertRaises(ApiError) as caught:
            client.get_balance()

        self.assertEqual(caught.exception.http_status, 403)
        self.assertEqual(caught.exception.api_status_code, 403)
        self.assertEqual(caught.exception.raw_body, raw_body)
        self.assertEqual(str(caught.exception), "Insufficient balance")

    def test_all_documented_endpoint_routes(self) -> None:
        routes: list[tuple[str, str]] = []

        def transport(request: Request, _: float) -> tuple[int, bytes]:
            self.assertIsNotNone(request.method)
            routes.append((cast(str, request.method), request.full_url))
            status = 201 if request.method == "POST" else 200
            data: dict[str, Any]
            if request.full_url.endswith("/wallets/balance"):
                data = (
                    {"gram": "14.2500", "usdt": "125.5000"}
                    if request.method == "GET"
                    else {"address": "UQTEST", "memo": "test-memo"}
                )
            elif request.full_url.endswith("/purchase/advertisement/check"):
                data = {"isValid": True, "message": "OK", "minAmount": 20}
            elif "/purchase/" in request.full_url:
                data = {
                    "orderId": "7ba77616-7706-4215-9e6f-b6c67e4df292",
                    "status": "processing",
                    "idempotencyKey": "route_test_0001",
                }
            elif "/orders?" in request.full_url:
                data = {
                    "data": [sample_order()],
                    "total": 1,
                    "limit": 100,
                    "offset": 10,
                }
            else:
                data = sample_order()
            return status, json.dumps({"statusCode": status, "data": data}).encode()

        client = GramixClient(
            "test-key",
            base_url="https://example.test/api/v1",
            transport=transport,
        )
        client.get_balance()
        client.get_deposit_details()
        client.purchase_stars("telegram_user", "usdt", 50, "stars_route_0001")
        client.purchase_premium("telegram_user", "gram", 6, "premium_route_0001")
        client.purchase_gram("telegram_user", "gram", 1, "gram_route_0001")
        client.check_advertisement(ADS_ACCOUNT_ID, 20)
        client.purchase_advertisement(ADS_ACCOUNT_ID, "usdt", 20, "ads_route_0001")
        client.list_orders(limit=100, offset=10)
        client.get_order("f47ac10b-58cc-4372-a567-0e02b2c3d479")

        self.assertEqual(
            routes,
            [
                ("GET", "https://example.test/api/v1/wallets/balance"),
                ("POST", "https://example.test/api/v1/wallets/balance"),
                ("POST", "https://example.test/api/v1/purchase/stars"),
                ("POST", "https://example.test/api/v1/purchase/premium/6"),
                ("POST", "https://example.test/api/v1/purchase/gram"),
                ("POST", "https://example.test/api/v1/purchase/advertisement/check"),
                ("POST", "https://example.test/api/v1/purchase/advertisement"),
                ("GET", "https://example.test/api/v1/orders?limit=100&offset=10"),
                (
                    "GET",
                    "https://example.test/api/v1/orders/"
                    "f47ac10b-58cc-4372-a567-0e02b2c3d479",
                ),
            ],
        )

    def test_invalid_success_response_is_rejected(self) -> None:
        client = GramixClient(
            "test-key",
            transport=lambda _request, _timeout: (
                200,
                b'{"statusCode":200,"data":{"gram":12,"usdt":"1.0000"}}',
            ),
        )
        with self.assertRaises(InvalidResponseError) as caught:
            client.get_balance()
        self.assertEqual(caught.exception.http_status, 200)

    def test_order_extra_data_matches_declared_types(self) -> None:
        for field in ("quantityStars", "quantityCoins", "quantityGrams"):
            for value in ("100", True, 1.5, None):
                with self.subTest(field=field, value=value):
                    order = {**sample_order(), "extraData": {field: value}}
                    client = GramixClient(
                        "test-key",
                        transport=lambda r, t: (
                            200,
                            json.dumps({"statusCode": 200, "data": order}).encode(),
                        ),
                    )
                    with self.assertRaises(InvalidResponseError):
                        client.get_order(order["id"])

    def test_order_extra_data_accepts_optional_and_unknown_fields(self) -> None:
        for extra in (
            None,
            {},
            {"quantityCoins": 100},
            {"quantityStars": 50},
            {"quantityGrams": 20},
            {"future": "value"},
        ):
            with self.subTest(extra=extra):
                order = {**sample_order(), "extraData": extra}
                client = GramixClient(
                    "test-key",
                    transport=lambda r, t: (
                        200,
                        json.dumps({"statusCode": 200, "data": order}).encode(),
                    ),
                )
                self.assertEqual(client.get_order(order["id"])["extraData"], extra)

    def test_local_validation(self) -> None:
        client = GramixClient(
            "test-key",
            transport=lambda _request, _timeout: (
                200,
                b'{"statusCode":200,"data":{}}',
            ),
        )
        with self.assertRaises(ValueError):
            client.purchase_premium(
                "telegram_user",
                "usdt",
                cast(Any, 4),
                "premium_test_0001",
            )
        with self.assertRaises(ValueError):
            client.purchase_stars("1username", "usdt", 50, "stars_test_0001")
        with self.assertRaises(ValueError):
            client.list_orders(limit=101)
        with self.assertRaises(ValueError):
            client.get_order("not-a-uuid")
        with self.assertRaises(ValueError):
            GramixClient("test-key", base_url="file:///tmp/api")

    def test_webhook_parser_validates_event_coherence(self) -> None:
        event = parse_webhook_event(
            {
                "event": "order.completed",
                "orderId": "7ba77616-7706-4215-9e6f-b6c67e4df292",
                "status": "completed",
                "processingStatus": "completed_fragment_purchase",
                "type": "stars",
                "amount": "7.6500",
                "currency": "usd",
                "recipientName": "telegram_user",
                "createdAt": "2026-07-13T10:20:30.000Z",
            }
        )
        self.assertEqual(event["status"], "completed")
        with self.assertRaises(ValueError):
            parse_webhook_event({**event, "status": "failed"})


def advertisement_client(
    data: dict[str, Any], calls: list[Request] | None = None
) -> GramixClient:
    def transport(request: Request, _: float) -> tuple[int, bytes]:
        if calls is not None:
            calls.append(request)
        return 201, json.dumps({"statusCode": 201, "data": data}).encode()

    return GramixClient(
        "test-key", base_url="https://example.test/api/v1", transport=transport
    )


class AdvertisementTests(unittest.TestCase):
    def test_check_builds_request_without_idempotency_key(self) -> None:
        calls: list[Request] = []
        data = {"isValid": True, "message": "OK", "minAmount": 20}
        result = advertisement_client(data, calls).check_advertisement(
            ADS_ACCOUNT_ID, 20
        )

        self.assertEqual(result, data)
        request = calls[0]
        self.assertEqual(
            request.full_url,
            "https://example.test/api/v1/purchase/advertisement/check",
        )
        self.assertEqual(request.method, "POST")
        self.assertIsNone(request.get_header("Idempotency-key"))
        self.assertEqual(request.get_header("X-api-key"), "test-key")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(
            json.loads(cast(bytes, request.data)),
            {"adsAccountId": ADS_ACCOUNT_ID, "amount": 20},
        )

    def test_check_accepts_optional_and_unknown_fields(self) -> None:
        for data in (
            {"isValid": True, "message": "OK", "minAmount": 20},
            {
                "isValid": False,
                "message": "Minimum top-up amount is 20 GRAM",
                "minAmount": 20,
                "code": ADVERTISEMENT_AMOUNT_BELOW_MINIMUM_TWENTY,
            },
            {"isValid": False, "message": "Advertisement account cannot be recharged"},
            {"isValid": False, "message": "Other", "code": "FUTURE_CODE"},
            {"isValid": True, "message": "OK", "future": {"key": 1}},
        ):
            with self.subTest(data=data):
                self.assertEqual(
                    advertisement_client(data).check_advertisement(ADS_ACCOUNT_ID, 20),
                    data,
                )

    def test_check_treats_null_optional_fields_as_absent(self) -> None:
        data = {"isValid": False, "message": "No", "minAmount": None, "code": None}
        self.assertEqual(
            advertisement_client(data).check_advertisement(ADS_ACCOUNT_ID, 20),
            {"isValid": False, "message": "No"},
        )

    def test_check_rejects_malformed_response(self) -> None:
        valid = {"isValid": True, "message": "OK"}
        for change in (
            {"isValid": "true"},
            {"isValid": 1},
            {"isValid": None},
            {"message": None},
            {"minAmount": "20"},
            {"minAmount": True},
            {"minAmount": 20.0},
            {"code": 5},
        ):
            with self.subTest(change=change), self.assertRaises(InvalidResponseError):
                advertisement_client({**valid, **change}).check_advertisement(
                    ADS_ACCOUNT_ID, 20
                )
        data = {"message": "OK"}
        with self.assertRaises(InvalidResponseError):
            advertisement_client(data).check_advertisement(ADS_ACCOUNT_ID, 20)

    def test_purchase_builds_request_with_idempotency_key(self) -> None:
        purchase = {
            "orderId": "7ba77616-7706-4215-9e6f-b6c67e4df292",
            "status": "processing",
            "idempotencyKey": "ads_test_0001",
        }
        for currency in ("gram", "usdt"):
            with self.subTest(currency=currency):
                calls: list[Request] = []
                result = advertisement_client(purchase, calls).purchase_advertisement(
                    ADS_ACCOUNT_ID, cast(Any, currency), 10_000, "ads_test_0001"
                )
                self.assertEqual(result, purchase)
                request = calls[0]
                self.assertEqual(
                    request.full_url,
                    "https://example.test/api/v1/purchase/advertisement",
                )
                self.assertEqual(request.method, "POST")
                self.assertEqual(request.get_header("Idempotency-key"), "ads_test_0001")
                self.assertEqual(
                    json.loads(cast(bytes, request.data)),
                    {
                        "adsAccountId": ADS_ACCOUNT_ID,
                        "paymentCurrency": currency,
                        "amount": 10_000,
                    },
                )

    def test_ads_account_id_case_is_preserved(self) -> None:
        for ads_account_id in (
            "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_AbCdEfGhIjKlMnOpQrStUvWxYz",
            ADS_ACCOUNT_ID,
            "".join(char * 8 for char in "ab-_A1cD"),  # runs of eight are allowed
        ):
            with self.subTest(ads_account_id=ads_account_id):
                calls: list[Request] = []
                advertisement_client(
                    {"isValid": True, "message": "OK"}, calls
                ).check_advertisement(ads_account_id, 1)
                body = json.loads(cast(bytes, calls[0].data))
                self.assertEqual(body["adsAccountId"], ads_account_id)

    def test_invalid_arguments_are_rejected_before_transport(self) -> None:
        def transport(request: Request, timeout: float) -> tuple[int, bytes]:
            self.fail("Invalid advertisement request must not reach the API")

        client = GramixClient("test-key", transport=transport)
        for ads_account_id in (
            "short_id",
            ADS_ACCOUNT_ID[:63] + "!",
            ADS_ACCOUNT_ID + "A",
            ADS_ACCOUNT_ID[:63],
            ADS_ACCOUNT_ID[:63] + "\n",
            ADS_ACCOUNT_ID + "\n",
            " " + ADS_ACCOUNT_ID[1:],
            "a" * 9 + ADS_ACCOUNT_ID[9:],
            ADS_ACCOUNT_ID[:55] + "-" * 9,
            "",
            None,
            64,
        ):
            with self.subTest(ads_account_id=ads_account_id):
                with self.assertRaises(ValueError):
                    client.check_advertisement(cast(Any, ads_account_id), 20)
                with self.assertRaises(ValueError):
                    client.purchase_advertisement(
                        cast(Any, ads_account_id), "gram", 20, "ads_test_0001"
                    )
        for amount in (0, -1, 10_001, True, False, 2.5, 20.0, float("nan"), "20"):
            with self.subTest(amount=amount):
                with self.assertRaises(ValueError):
                    client.check_advertisement(ADS_ACCOUNT_ID, cast(Any, amount))
                with self.assertRaises(ValueError):
                    client.purchase_advertisement(
                        ADS_ACCOUNT_ID, "gram", cast(Any, amount), "ads_test_0001"
                    )
        for currency in ("ton", "USDT", "usd", "", None):
            with self.subTest(currency=currency), self.assertRaises(ValueError):
                client.purchase_advertisement(
                    ADS_ACCOUNT_ID, cast(Any, currency), 20, "ads_test_0001"
                )
        for key in ("short", "has space_0001", None):
            with self.subTest(key=key), self.assertRaises(ValueError):
                client.purchase_advertisement(
                    ADS_ACCOUNT_ID, "usdt", 20, cast(Any, key)
                )

    def test_advertisement_order_and_webhook(self) -> None:
        order = {
            **sample_order(),
            "type": "advertisement",
            "currency": "gram",
            "amount": "20.0000",
            "recipientName": ADS_ACCOUNT_ID,
            "extraData": {"quantityGrams": 20},
        }
        client = GramixClient(
            "test-key",
            transport=lambda r, t: (
                200,
                json.dumps({"statusCode": 200, "data": order}).encode(),
            ),
        )
        self.assertEqual(client.get_order(order["id"]), order)
        page = {"data": [order], "total": 1, "limit": 20, "offset": 0}
        listing = GramixClient(
            "test-key",
            transport=lambda r, t: (
                200,
                json.dumps({"statusCode": 200, "data": page}).encode(),
            ),
        ).list_orders()
        self.assertEqual(listing["data"][0]["recipientName"], ADS_ACCOUNT_ID)

        event = parse_webhook_event(
            {
                "event": "order.failed",
                "orderId": order["id"],
                "status": "failed",
                "processingStatus": "failure_fragment_purchase",
                "type": "advertisement",
                "amount": "20.0000",
                "currency": "gram",
                "recipientName": ADS_ACCOUNT_ID,
                "createdAt": "2026-11-09T10:20:30.000Z",
            }
        )
        self.assertEqual(event["type"], "advertisement")
        self.assertEqual(event["recipientName"], ADS_ACCOUNT_ID)


if __name__ == "__main__":
    unittest.main()
