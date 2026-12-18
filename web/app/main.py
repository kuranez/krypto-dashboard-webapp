"""
Main Dashboard Application
HoloViz Panel-based cryptocurrency dashboard with modular dashboard support.
"""

from pathlib import Path
import sys

# Ensure web root is on sys.path so `app`, `components`, and `figures` resolve uniformly
_web_root = Path(__file__).resolve().parent.parent
if str(_web_root) not in sys.path:
    sys.path.insert(0, str(_web_root))

import panel as pn
import param

from app.config import get_config
from app.dashboard_registry import DashboardRegistry
from components.helpers import has_loaded_data, load_market_data

pn.extension('plotly')
pn.config.respect_explicit_sizing = True

class DashboardApp(param.Parameterized):
    """Main dashboard application class."""
    
    selected_dashboard = param.Parameter(default=None)
    
    def __init__(self, **params):
        super().__init__(**params)
        self.config = get_config()
        self.registry = DashboardRegistry()
        self.current_dashboard_instance = None
        self.current_dashboard_name = None
        self.dashboard_instances = {}
        self.dashboard_layouts = {}
        self._data_version = 0
        self._instance_versions = {}
        self.registry.discover_dashboards()
        # Create UI components
        self._create_main_area()
        self._create_header()
        # Load initial dashboard
        dashboard_names = list(self.registry.get_available_dashboards().keys())
        if dashboard_names:
            self._load_dashboard(dashboard_names[0])
        
    def _create_header(self):
        """Create the header with logo and dashboard selector."""
        dashboard_names = list(self.registry.get_available_dashboards().keys())
        
        # Title
        title_pane = pn.pane.Markdown(
            "### Select a Dashboard",
            styles={'color': 'white', 'margin': '0px'},
            margin=(10, 20)
        )
        
        # Dashboard selector with white text
        self.dashboard_selector = pn.widgets.Select(
            name='',
            options=dashboard_names,
            value=dashboard_names[0] if dashboard_names else None,
            width=300,
            margin=(5, 10),
            styles={'color': '#47356A'}
        )
        
        # Load Data button
        self.load_data_button = pn.widgets.Button(
            name='Load Data',
            button_type='primary',
            width=120,
            margin=(5, 10),
            styles={'color': 'white'}
        )
        
        self.dashboard_selector.param.watch(self._on_dashboard_change, 'value')
        self.load_data_button.on_click(self._on_load_data_click)
        
        # Create header row without logo (logo is in template)
        self.header_row = pn.Row(
            title_pane,
            pn.Spacer(),
            self.dashboard_selector,
            self.load_data_button,
            sizing_mode='stretch_width',
            styles={'background': self.config.primary_color, 'padding': '20px', 'border-radius': '4px'},
            height=70
        )
    
    def _create_main_area(self):
        """Create the main content area."""
        # Use a Column so we can update it reactively
        self.main_content = pn.Column(
            pn.pane.Markdown(
                "## Welcome to Crypto Dashboard\nSelect a dashboard from the menu above.",
                margin=(20, 20),
            ),
            sizing_mode='stretch_width'
        )
    
    def _on_dashboard_change(self, event):
        """Handle dashboard selection change."""
        if event.new:
            self._load_dashboard(event.new)
    
    def _on_load_data_click(self, event):
        """Load shared market data once for every dashboard and refresh active view."""
        self.load_data_button.disabled = True
        self.load_data_button.name = 'Loading...'
        try:
            load_market_data(self.config.available_symbols, force_refresh=True)
            self._data_version += 1
            if self.current_dashboard_instance and hasattr(self.current_dashboard_instance, 'refresh_data'):
                self.current_dashboard_instance.refresh_data()
                if self.current_dashboard_name:
                    self._instance_versions[self.current_dashboard_name] = self._data_version
        finally:
            self.load_data_button.name = 'Load Data'
            self.load_data_button.disabled = False
    
    def _load_dashboard(self, dashboard_name):
        """Load and display the selected dashboard, reusing shared loaded data."""
        try:
            dashboard_class = self.registry.get_dashboard(dashboard_name)
            if dashboard_class:
                if dashboard_name not in self.dashboard_instances:
                    self.dashboard_instances[dashboard_name] = dashboard_class()
                self.current_dashboard_instance = self.dashboard_instances[dashboard_name]
                self.current_dashboard_name = dashboard_name

                try:
                    if dashboard_name not in self.dashboard_layouts:
                        self.dashboard_layouts[dashboard_name] = self.current_dashboard_instance.create_dashboard()

                    if has_loaded_data() and self._instance_versions.get(dashboard_name, -1) != self._data_version:
                        self.current_dashboard_instance.refresh_data()
                        self._instance_versions[dashboard_name] = self._data_version

                    self.main_content.clear()
                    self.main_content.append(self.dashboard_layouts[dashboard_name])
                except Exception as e:
                    error_pane = pn.pane.Markdown(
                        f"## Error Creating Dashboard\n\n```\n{str(e)}\n```\n\n"
                        f"Please check the dashboard implementation.",
                        styles={'background-color': '#ffebee', 'padding': '20px', 'border-radius': '4px'}
                    )
                    self.main_content.clear()
                    self.main_content.append(error_pane)
                
        except Exception as e:
            error_pane = pn.pane.Markdown(
                f"## Error Loading Dashboard\n\n```\n{str(e)}\n```",
                styles={'background-color': '#ffebee', 'padding': '20px', 'border-radius': '4px'}
            )
            self.main_content.clear()
            self.main_content.append(error_pane)
    
    def create_template(self):
        """Create and return the Panel application."""
        # Use FastListTemplate for proper title display
        template = pn.template.FastListTemplate(
            title="Cryptocurrency Dashboard",
            logo=str(Path(__file__).resolve().parent.parent / 'assets' / 'logo.png'),
            main=[self.header_row, self.main_content],
            main_layout=None,
            accent=self.config.accent_color,
            header_background=self.config.accent_color,
            theme_toggle=False
        )
        
        return template

def create_app():
    """Factory function to create the dashboard app."""
    app = DashboardApp()
    return app.create_template()

# Make the app servable for panel serve command
app = create_app()
app.servable()

if __name__ == "__main__":
    # For development, show the app
    app.show(port=5007)
