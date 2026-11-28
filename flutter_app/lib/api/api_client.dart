import "dart:convert";

import "package:http/http.dart" as http;

import "../config.dart";

class ApiException implements Exception {
  ApiException(this.statusCode, this.message);
  final int statusCode;
  final String message;

  @override
  String toString() => message;
}

class ApiClient {
  ApiClient({this.baseUrl = apiBaseUrl});

  final String baseUrl;
  String? token;

  Map<String, String> _headers({bool auth = true}) {
    final headers = {"Content-Type": "application/json"};
    if (auth && token != null && token!.isNotEmpty) {
      headers["Authorization"] = "Bearer $token";
    }
    return headers;
  }

  Future<Map<String, dynamic>> _json(
    String method,
    String path, {
    Map<String, dynamic>? body,
    bool auth = true,
    Map<String, String>? extraHeaders,
  }) async {
    final uri = Uri.parse("$baseUrl$path");
    final encoded = body == null ? null : jsonEncode(body);
    final headers = _headers(auth: auth);
    if (extraHeaders != null) {
      headers.addAll(extraHeaders);
    }
    late http.Response res;
    switch (method) {
      case "GET":
        res = await http.get(uri, headers: headers);
        break;
      case "POST":
        res = await http.post(uri, headers: headers, body: encoded);
        break;
      case "PUT":
        res = await http.put(uri, headers: headers, body: encoded);
        break;
      case "PATCH":
        res = await http.patch(uri, headers: headers, body: encoded);
        break;
      default:
        throw ApiException(0, "unsupported method");
    }
    Map<String, dynamic> data = {};
    if (res.body.isNotEmpty) {
      final decoded = jsonDecode(res.body);
      if (decoded is Map<String, dynamic>) {
        data = decoded;
      }
    }
    if (res.statusCode >= 400) {
      final detail = data["detail"];
      throw ApiException(
        res.statusCode,
        detail is String ? detail : "リクエストに失敗しました（${res.statusCode}）",
      );
    }
    return data;
  }

  Future<Map<String, dynamic>> register({
    required String displayName,
    required String pin,
    String email = "",
  }) {
    return _json(
      "POST",
      "/api/v2/auth/register",
      body: {
        "display_name": displayName,
        "username": displayName,
        "pin": pin,
        "email": email,
      },
      auth: false,
    );
  }

  Future<Map<String, dynamic>> login({
    required String displayName,
    required String pin,
  }) {
    return _json(
      "POST",
      "/api/v2/auth/login",
      body: {"display_name": displayName, "username": displayName, "pin": pin},
      auth: false,
    );
  }

  Future<Map<String, dynamic>> forgotPassword(String email) {
    return _json(
      "POST",
      "/api/v2/auth/forgot-password",
      body: {"email": email},
      auth: false,
    );
  }

  Future<Map<String, dynamic>> resetPassword({
    required String token,
    required String pin,
  }) {
    return _json(
      "POST",
      "/api/v2/auth/reset-password",
      body: {"token": token, "pin": pin},
      auth: false,
    );
  }

  Future<List<dynamic>> inventory() async {
    final data = await _json("GET", "/api/v2/inventory");
    return (data["items"] as List?) ?? [];
  }

  Future<Map<String, dynamic>> addStaple(String stapleId, {double quantity = 1, String unit = "個"}) {
    return _json(
      "POST",
      "/api/v2/inventory/items",
      body: {"staple_id": stapleId, "quantity": quantity, "unit": unit},
    );
  }

  Future<Map<String, dynamic>> householdSettings() {
    return _json("GET", "/api/v2/household/settings");
  }

  Future<Map<String, dynamic>> saveHousehold(Map<String, bool> flags) {
    return _json("POST", "/api/v2/household/settings", body: flags);
  }

  Future<int> calendarMaxDays() async {
    final data = await _json("GET", "/api/v2/calendar/limits", auth: false);
    return (data["max_days"] as num?)?.toInt() ?? maxCalendarDays;
  }

  Future<Map<String, dynamic>> generateCalendar({
    required int days,
    String startDate = "",
    List<Map<String, dynamic>> slots = const [],
  }) {
    return _json(
      "POST",
      "/api/v2/calendar/generate",
      body: {
        "days": days,
        "start_date": startDate,
        "slots": slots,
      },
    );
  }

  Future<Map<String, dynamic>> updateCalendarSlot({
    required int slotId,
    String genre = "",
    String mood = "",
    String freeRequest = "",
  }) {
    return _json(
      "PATCH",
      "/api/calendar/slots/$slotId",
      body: {
        "genre": genre,
        "mood": mood,
        "free_request": freeRequest,
      },
    );
  }

  Future<List<dynamic>> recipes({String q = ""}) async {
    final query = q.trim().isEmpty ? "" : "?q=${Uri.encodeQueryComponent(q.trim())}";
    final data = await _json("GET", "/api/v2/recipes$query");
    return (data["recipes"] as List?) ?? [];
  }

  Future<Map<String, dynamic>> recipeDetail(String recipeId) {
    return _json("GET", "/api/v2/recipes/$recipeId");
  }

  Future<List<dynamic>> preparedMeals() async {
    final data = await _json("GET", "/api/v2/prepared-meals");
    return (data["items"] as List?) ?? [];
  }

  Future<Map<String, dynamic>> savePreparedMeal({
    required String recipeName,
    String masterRecipeId = "",
    double servings = 4,
  }) {
    return _json(
      "POST",
      "/api/v2/prepared-meals",
      body: {
        "recipe_name": recipeName,
        "master_recipe_id": masterRecipeId,
        "servings": servings,
      },
    );
  }

  Future<Map<String, dynamic>> eatPreparedMeal(int mealId, {String memo = ""}) {
    return _json(
      "POST",
      "/api/v2/prepared-meals/$mealId/eat",
      body: {"servings": 1, "memo": memo},
    );
  }

  Future<Map<String, dynamic>> updateDisplayName(String displayName) {
    return _json("POST", "/api/v2/users/me", body: {"display_name": displayName});
  }

  Future<Map<String, dynamic>> updateProfile(Map<String, dynamic> body) {
    return _json("POST", "/api/v2/users/me", body: body);
  }

  Future<Map<String, dynamic>> guest({required String deviceId, String displayName = ""}) {
    return _json(
      "POST",
      "/api/auth/guest",
      body: {"device_id": deviceId, "display_name": displayName},
      auth: false,
    );
  }

  Future<Map<String, dynamic>> recipeRecommendations(String recipeId) {
    return _json("GET", "/api/recipes/$recipeId/recommendations");
  }

  Future<Map<String, dynamic>> me() {
    return _json("GET", "/api/users/me");
  }

  Future<Map<String, dynamic>> joinFamily(String inviteToken) {
    return _json(
      "POST",
      "/api/users/join_family",
      body: {"invite_token": inviteToken},
    );
  }

  Future<Map<String, dynamic>> eatMeal(
    Map<String, dynamic> payload, {
    String? idempotencyKey,
  }) {
    final key = idempotencyKey ?? payload["idempotency_key"] as String?;
    return _json(
      "POST",
      "/api/meals/eat",
      body: payload,
      extraHeaders: (key != null && key.isNotEmpty) ? {"Idempotency-Key": key} : null,
    );
  }

  Future<Map<String, dynamic>> cookingHistory({
    required int userId,
    int limit = 20,
    int offset = 0,
  }) {
    return _json(
      "GET",
      "/api/users/$userId/cooking_history?limit=$limit&offset=$offset",
    );
  }

  Future<Map<String, dynamic>> shoppingHistory({
    required int familyId,
    int limit = 20,
    int offset = 0,
  }) {
    return _json(
      "GET",
      "/api/family/$familyId/shopping_history?limit=$limit&offset=$offset",
    );
  }

  Future<Map<String, dynamic>> registerDevice({
    required String fcmToken,
    String platform = "",
    String deviceName = "",
  }) {
    return _json(
      "PUT",
      "/api/users/me/devices",
      body: {
        "fcm_token": fcmToken,
        "platform": platform,
        "device_name": deviceName,
      },
    );
  }
}
