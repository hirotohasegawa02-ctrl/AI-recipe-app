import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "api/api_client.dart";
import "screens/calendar_screen.dart";
import "screens/inventory_screen.dart";
import "screens/login_screen.dart";
import "screens/my_page_screen.dart";
import "screens/recipe_screen.dart";

void main() {
  runApp(const ProviderScope(child: SmartKitchenApp()));
}

class SmartKitchenApp extends StatefulWidget {
  const SmartKitchenApp({super.key});

  @override
  State<SmartKitchenApp> createState() => _SmartKitchenAppState();
}

class _SmartKitchenAppState extends State<SmartKitchenApp> {
  final api = ApiClient();
  bool _authed = false;
  int _index = 0;
  String _displayName = "ゲスト";

  static const _titles = ["在庫", "レシピ", "献立", "マイページ"];

  void _logout() {
    api.token = null;
    setState(() {
      _authed = false;
      _index = 0;
      _displayName = "ゲスト";
    });
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: "Smart Kitchen",
      theme: ThemeData(
        colorSchemeSeed: const Color(0xFF3B7A4A),
        useMaterial3: true,
        scaffoldBackgroundColor: const Color(0xFFF4F6F2),
        appBarTheme: const AppBarTheme(
          centerTitle: false,
          scrolledUnderElevation: 0,
        ),
      ),
      home: _authed
          ? Scaffold(
              appBar: AppBar(title: Text(_titles[_index])),
              body: IndexedStack(
                index: _index,
                children: [
                  InventoryScreen(api: api),
                  RecipeScreen(api: api),
                  CalendarScreen(api: api),
                  MyPageScreen(
                    api: api,
                    displayName: _displayName,
                    onLogout: _logout,
                  ),
                ],
              ),
              bottomNavigationBar: NavigationBar(
                selectedIndex: _index,
                onDestinationSelected: (value) => setState(() => _index = value),
                destinations: const [
                  NavigationDestination(icon: Icon(Icons.kitchen_outlined), label: "在庫"),
                  NavigationDestination(icon: Icon(Icons.menu_book_outlined), label: "レシピ"),
                  NavigationDestination(icon: Icon(Icons.calendar_month_outlined), label: "献立"),
                  NavigationDestination(icon: Icon(Icons.person_outline), label: "マイページ"),
                ],
              ),
            )
          : LoginScreen(
              api: api,
              onAuthed: (name) => setState(() {
                _displayName = name.trim().isEmpty ? "ゲスト" : name.trim();
                _authed = true;
                _index = 0;
              }),
              onPreviewMyPage: () => setState(() {
                _displayName = "ゲスト";
                _authed = true;
                _index = 3;
              }),
            ),
    );
  }
}
