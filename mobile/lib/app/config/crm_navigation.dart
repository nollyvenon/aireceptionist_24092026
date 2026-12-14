import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

/// One entry in the CRM section of the dashboard drawer.
class CrmDestination {
  const CrmDestination(
      {required this.label, required this.icon, required this.path});

  final String label;
  final IconData icon;
  final String path;
}

/// The CRM screens, in the order of the web dashboard sidebar.
const List<CrmDestination> kCrmDestinations = [
  CrmDestination(label: 'Inbox', icon: Icons.inbox, path: '/inbox'),
  CrmDestination(
      label: 'Pipeline', icon: Icons.stacked_line_chart, path: '/pipeline'),
  CrmDestination(label: 'Leads', icon: Icons.person_search, path: '/leads'),
  CrmDestination(label: 'Tasks', icon: Icons.check_box, path: '/tasks'),
  CrmDestination(label: 'Companies', icon: Icons.business, path: '/companies'),
  CrmDestination(label: 'Campaigns', icon: Icons.campaign, path: '/campaigns'),
  CrmDestination(label: 'Team', icon: Icons.groups, path: '/team'),
];

/// Drawer listing the CRM screens. Each entry pushes its route so Back returns to the dashboard.
class CrmNavigationDrawer extends StatelessWidget {
  const CrmNavigationDrawer({super.key});

  @override
  Widget build(BuildContext context) {
    return Drawer(
      child: SafeArea(
        child: ListView(
          children: [
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text('CRM',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
            ),
            for (final destination in kCrmDestinations)
              ListTile(
                key: Key('crm-nav-${destination.path.substring(1)}'),
                leading: Icon(destination.icon),
                title: Text(destination.label),
                onTap: () {
                  Navigator.of(context).pop();
                  context.push(destination.path);
                },
              ),
          ],
        ),
      ),
    );
  }
}
