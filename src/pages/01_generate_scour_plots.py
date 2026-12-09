import pandas as pd
import numpy as np 

import io
import warnings
from PIL import Image
import struct

warnings.simplefilter(action='ignore', category=FutureWarning)
import streamlit as st

from utils.plotting_utils.plotting_utils import generate_figure

from utils.plotting_utils.data_processing_utils import create_Mainfigure, generate_pier_scour_df, draw_abutments, draw_riprap, abutment_face_stations, find_abutment_ids, parse_slope

st.set_page_config(layout='wide')



# Set the title and description of the Streamlit app
#st.set_page_config(page_title="Generate Scour Plots", layout="wide")

st.title("Generate Scour Plots")
st.subheader("This application generates scour plots based on the provided scour data and recurrence intervals.")
st.write("Please upload the scour data file (scour_data.csv) in CSV format.")
st.write("*This file is created by the scour worksheet by clicking the 'Generate Scour Data for Plotting' button and is saved in the same folder as the scour workbook.")
# Set the page configuration
with st.sidebar:
    st.header("File Upload")
    st.subheader("Please upload the scour data file.")
    bridge_data = st.file_uploader("Choose a file")
    st.divider()
    #yes no dropdown for lateral stability

    lateral_stability = st.selectbox(
                            "Is the channel laterally stable?",
                            ("No","Yes")
                            )
    st.divider()
    cs_condition_mc = st.selectbox("Apply Clear Water or Live Bed Contraction Scour to Main Channel?", ("LB", "CW"))
    st.divider()
    smooth_gl = st.selectbox("Apply smoothing to ground line? If no, the smoothing coefficient is not applicable.", ("No","Yes"))
    line_smoothing_coeff = st.sidebar.number_input(
                            "Line Smoothing Coefficient",
                            min_value=0.0,
                            max_value=10.0,
                            value=(0.5),step = 0.05 # default range
                            )
    st.divider()
    
    pier_scourCone_shift = st.sidebar.number_input(
                            "Scour Cone Slope Scaler",
                            min_value=0.1,
                            max_value=2.0,
                            value=(0.8),step = 0.05 # default range
                            )
    scourCone_elev_shift = st.sidebar.number_input(
                            "Scour Cone Elevation Shift (ft)",
                            min_value=-30.0,
                            max_value=30.0,
                            value=(0.0),step = 0.25 # default range
                            )
    
    left_tieIn_shift = st.sidebar.number_input(
                            "Left Local Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    right_tieIn_shift = st.sidebar.number_input(
                            "Right Local Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    st.divider()
    left_abut_shift = st.sidebar.number_input(
                            "Left Contraction Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    left_abut_match = st.sidebar.number_input(
                            "Left Abutment Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    
    right_abut_shift = st.sidebar.number_input(
                            "Right Contraction Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    right_abut_match = st.sidebar.number_input(
                            "Right Abutment Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    st.divider()
    fig_width = st.sidebar.number_input(
                            "Figure Width (in)",
                            min_value=-50,
                            max_value=50,
                            value=(15),step = 1 # default range
                            )
    fig_height = st.sidebar.number_input(
                            "Figure Height (in)",
                            min_value=-50,
                            max_value=50,
                            value=(5),step = 1 # default range
                            )
    h_scale = st.sidebar.selectbox(
                            "Horizontal Scale (1 in = ft)",
                            ["Auto", 1, 2, 3, 4, 5, 6, 10, 20, 30, 40, 50, 60, 100, 200, 300, 400, 500, 600, 1000],
                            index=0,
                            help="Engineer's scale for stationing. Auto picks the smallest standard scale that fits the section in the figure width.")
    v_scale = st.sidebar.selectbox(
                            "Vertical Scale (1 in = ft)",
                            ["Auto", 0.5, 1, 2, 3, 4, 5, 6, 10, 20, 30, 40, 50, 60, 100],
                            index=0,
                            help="Engineer's scale for elevation. Auto picks the smallest standard scale that fits the section in the figure height.")
    font_scale = st.sidebar.slider(
                            "Figure Font Size (%)",
                            min_value=50, max_value=200, value=100, step=10,
                            help="Scales every label, call-out, dimension, legend, axis label and the title block. 100% is the standard drawing size; e.g. 150% makes all text 50% larger. The margins grow with the text so labels still fit.")
    st.sidebar.divider()
    fillet_in = st.sidebar.number_input(
                            "Deck-to-Abutment Fillet (in)",
                            min_value=0.0, max_value=60.0, value=12.0, step=1.0,
                            help="45-degree fillet where the deck soffit meets each abutment wall, e.g. 12 for a 12\" fillet. Use 0 for a square corner.")
    close_footings = st.sidebar.checkbox(
                            "Close footing tops", value=True,
                            help="Draws the top of each footing across the bottom of the stem so footings read as closed blocks.")
    st.sidebar.divider()
    draw_railing = st.sidebar.checkbox(
                            "Draw bridge railing", value=False,
                            help="Adds a generic railing (posts and rails) along the top of the bridge deck.")
    railing_height = 3.5
    railing_post_spacing = 8.0
    railing_rails = 2
    if draw_railing:
        railing_height = st.sidebar.number_input(
                            "Railing Height (ft)", min_value=0.5, max_value=15.0, value=3.5, step=0.25,
                            help="Height of the top rail above the top of deck, e.g. 3.5 ft (42 in).")
        railing_post_spacing = st.sidebar.number_input(
                            "Railing Post Spacing (ft)", min_value=1.0, max_value=100.0, value=8.0, step=0.5)
        railing_rails = st.sidebar.number_input(
                            "Number of Rails", min_value=1, max_value=6, value=2, step=1,
                            help="Top rail plus evenly spaced intermediate rails.")
    


# Generate scour data based on the flags
if bridge_data is not None:
    bridge_data = pd.read_csv(bridge_data) 
    structure_data = generate_pier_scour_df(bridge_data)

    
    
    st.divider()
    
    all_pile_elements=  structure_data[9]
    #find the number of rows in the pier data dict and write it to the streamlit app
    #delete all nan values from all_pile_elements and reset the index
    all_pile_elements = all_pile_elements.dropna().reset_index(drop=True)
    
    st.subheader("Bridge Deck Geometry Data:")
    
    bridge_low_chord= pd.DataFrame(structure_data[1])
   
    bridge_high_chord= pd.DataFrame(structure_data[2])
   
    ground_line= structure_data[3].dropna().reset_index(drop=True)
   
    scour_data_df=  structure_data[4].dropna().reset_index(drop=True)
    
   
    with st.expander("View Or Edit Scour Event Titles"):
        events= st.data_editor(pd.DataFrame(structure_data[6]).T).T.dropna().reset_index(drop=True)
   
    contraction_data= structure_data[7][:2]
    
    pile_data=  structure_data[8]
    
    
    all_pile_elements= structure_data[9]

    i=0
    
    
    events=events.to_numpy()
    with st.expander("View Or Edit Ground Line Station Shift"):
        offset_shift = st.number_input("Adjust stationing shift for groundline", min_value=-50, max_value=50, value=0, step=1)
    if offset_shift != 0:
        ground_line['Offset Station'] = ground_line['Offset Station'] + offset_shift

    with st.expander("View Or Edit Bridge Deck Station Shift"):
    
        deck_offset_left = st.number_input("Adjust Bridge Deck Left Station", min_value=-50.0, max_value=50.0, value=0.0, step=0.25)
        deck_offset_right = st.number_input("Adjust Bridge Deck Right Station", min_value=-50.0, max_value=50.0, value=0.0, step=0.25)

        bridge_low_chord.at[0,'Bent CL Sta'] += deck_offset_left
        bridge_low_chord.loc[bridge_low_chord.tail().index,'Bent CL Sta'] += deck_offset_right
        bridge_high_chord.at[0,'Bent CL Sta'] += deck_offset_left
        bridge_high_chord.loc[bridge_high_chord.tail().index,'Bent CL Sta'] += deck_offset_right
 
    with st.expander("View Or Edit Structure Information"):
        st.write("Use the table below to adjust the structure bent placement if needed. The Bent CL Sta values can be used to shift the piles left or right.")
        pier_data_dict=st.data_editor(pd.DataFrame(structure_data[0]).T).T

    with st.expander("View Or Edit WSE Data"):
        st.subheader("WSE Data:")
        wse_data= st.data_editor(pd.DataFrame(structure_data[5][:2]).T).T.dropna().reset_index(drop=True)
    
    #check box to enter sloping abutment data
    st.divider()
    draw_sloping_abutment = st.checkbox("Draw Sloping Abutments?")
    if draw_sloping_abutment:
        with st.expander("View Or Edit Sloping Abutment Data"):
            st.caption("Riprap is drawn HEC-23 style: a layer of constant thickness on the abutment slope, "
                       "a buried horizontal apron at the toe, and a filter layer underneath.")
            slope_hv = st.text_input("Abutment Slope (H:V)", value="2:1",
                                     help="Horizontal to vertical, e.g. 2:1, 2.5:1 or 1.5:1. Enter 0 (or flat) for no slope: "
                                          "the riprap is drawn as a straight blanket between the abutments at the Top of Slope "
                                          "Elevation, and the toe elevations and apron length are not used.")
            try:
                riprap_is_flat = parse_slope(slope_hv)[0] == 0
            except ValueError:
                riprap_is_flat = False
            if riprap_is_flat:
                st.info("No slope: riprap is drawn flat between the abutments at the top of slope (top of riprap) elevation. "
                        "Toe elevations and apron length are ignored.")
            rr_depth = st.number_input("Riprap Depth / Thickness (ft)", min_value=0.25, max_value=50.0, value=3.0, step=0.25,
                                       help="Measured perpendicular to the slope and vertically on the apron (2 x D50)")
            d50_in = st.number_input("Riprap D50 (in)", min_value=0.5, max_value=120.0, value=float(rr_depth*12/2), step=0.5,
                                     help="Median rock size. Shown in the call-out and used to size the drawn rocks. Default is half the riprap thickness.")
            apron_length = st.number_input("Apron Length (ft)", min_value=0.0, max_value=1000.0, value=10.0, step=0.5,
                                           help="Horizontal length of the apron from the toe of slope toward the channel")
            filter_thickness = st.number_input("Filter Thickness (ft)", min_value=0.0, max_value=10.0, value=0.5, step=0.25,
                                               help="Filter layer under the riprap. Use 0 to hide it.")
            filter_label = st.text_input("Filter Description", value="Filter",
                                         help="Text used in the filter call-out, e.g. Geotextile Filter or Granular Filter")
            show_riprap_dimensions = st.checkbox("Show riprap length dimensions", value=True,
                                                 help="Horizontal dimensions under the riprap: each slope and apron segment plus the overall length. Aprons that meet or overlap are dimensioned as one combined apron.")
            show_riprap_callouts = st.checkbox("Show elevation call-outs", value=True,
                                               help="Labels top of riprap, top of apron, bottom of riprap and bottom of filter elevations, the rock size and the filter.")

            left_top_initial = float(bridge_low_chord.at[0,"Bent CL Sta"])+2
            right_top_initial = float(bridge_low_chord['Bent CL Sta'].tail(1).values[0])-2
            top_elevation_initial = float(bridge_low_chord.at[0,"Low Chord Elev"])-3
            toe_elevation_initial = float(bridge_low_chord.at[0,"Low Chord Elev"])-15

            # channel-side face of each abutment wall: the riprap ends here, and by
            # default the slope starts here so the top of riprap is at the set elevation
            try:
                face_left_initial, face_right_initial = abutment_face_stations(
                    pier_data_dict, all_pile_elements["Bent ID"].dropna().tolist())
            except ValueError:
                face_left_initial, face_right_initial = left_top_initial, right_top_initial
            left_top_initial, right_top_initial = float(face_left_initial), float(face_right_initial)
            top_sta_left = st.number_input("Left Top of Slope Station (ft)", min_value=-10000.0, max_value=10000.0, value=left_top_initial, step=0.25,
                                           help="Defaults to the abutment wall face, so the riprap meets the wall at the top of slope elevation.")
            top_sta_right = st.number_input("Right Top of Slope Station (ft)", min_value=-10000.0, max_value=10000.0, value=right_top_initial, step=0.25,
                                            help="Defaults to the abutment wall face, so the riprap meets the wall at the top of slope elevation.")
            top_elevation_left = st.number_input("Left Top of Slope Elevation (ft)", min_value=0.0, max_value=10000.0, value=top_elevation_initial, step=0.25)
            top_elevation_right = st.number_input("Right Top of Slope Elevation (ft)", min_value=0.0, max_value=10000.0, value=top_elevation_initial, step=0.25)
            toe_elevation_left = st.number_input("Left Toe Elevation / Top of Apron (ft)", min_value=0.0, max_value=10000.0, value=toe_elevation_initial, step=0.25)
            toe_elevation_right = st.number_input("Right Toe Elevation / Top of Apron (ft)", min_value=0.0, max_value=10000.0, value=toe_elevation_initial, step=0.25)
            left_face_sta = st.number_input("Left Abutment Wall Face Station (riprap ends here) (ft)", min_value=-10000.0, max_value=10000.0,
                                            value=float(face_left_initial), step=0.25,
                                            help="Defaults to the channel-side face of the left abutment stem.")
            right_face_sta = st.number_input("Right Abutment Wall Face Station (riprap ends here) (ft)", min_value=-10000.0, max_value=10000.0,
                                             value=float(face_right_initial), step=0.25,
                                             help="Defaults to the channel-side face of the right abutment stem.")
            try:
                left_polygon_points, right_polygon_points, abutment_data_dict = draw_abutments(
                    top_sta_left, top_sta_right,
                    top_elevation_left, top_elevation_right,
                    toe_elevation_left, toe_elevation_right,
                    slope=slope_hv, rr_depth=rr_depth, apron_length=apron_length,
                    filter_thickness=filter_thickness, d50=d50_in / 12.0)
                if not riprap_is_flat:
                    st.write(f"Computed toe stations: left {abutment_data_dict['left']['toe'][0]:.2f} ft, "
                             f"right {abutment_data_dict['right']['toe'][0]:.2f} ft")
            except ValueError as err:
                st.error(f"Sloping abutment input error: {err}")
                draw_sloping_abutment = False
                left_polygon_points = right_polygon_points = abutment_data_dict = None
                left_face_sta = right_face_sta = None
    # ---- wingwalls ----
    draw_wingwalls_cb = st.checkbox("Draw Wingwalls?",
                                    help="Draws wingwalls in elevation beyond each abutment, extending from the back face of the abutment stem along the bank.")
    wingwalls = None
    if draw_wingwalls_cb:
        with st.expander("View Or Edit Wingwall Data"):
            try:
                ww_left_id, ww_right_id = find_abutment_ids(pier_data_dict, all_pile_elements["Bent ID"].dropna().tolist())
            except ValueError:
                ww_left_id = ww_right_id = None
            gl_sta = pd.to_numeric(ground_line['Offset Station'], errors='coerce')
            gl_el = pd.to_numeric(ground_line['Elev'], errors='coerce')

            def _ww_defaults(bid, d):
                pdat = pier_data_dict[bid]
                half = max(float(pdat['Pier Stem Top Width']), float(pdat['Pier Stem Bottom Width'])) / 2.0
                back = float(pdat['Bent CL Sta']) + d * half
                top0 = float(pdat['High Chord Elev'])
                bot = float(pdat['Bottom of Footing Elev']) + float(pdat['Footing Height']) + float(pdat['Footing Cap Height'])
                length = 15.0
                g_end = float(np.interp(back + d * length, gl_sta, gl_el))
                ft = float(pdat['Footing Height']) + float(pdat['Footing Cap Height'])
                return length, top0, max(g_end + 1.0, bot + 1.0), bot, ft

            wingwalls = {}
            for side_name, bid, d in (("Left", ww_left_id, -1), ("Right", ww_right_id, +1)):
                if bid is None:
                    continue
                st.markdown(f"**{side_name} Wingwall**")
                on = st.checkbox(f"Draw {side_name.lower()} wingwall", value=True, key=f"ww_on_{side_name}")
                if not on:
                    continue
                try:
                    l0, t0, t1, b0, ft0 = _ww_defaults(bid, d)
                except Exception:
                    l0, t0, t1, b0, ft0 = 15.0, 0.0, 0.0, 0.0, 1.5
                c1, c2 = st.columns(2)
                length = c1.number_input(f"{side_name} Wingwall Length (ft)", min_value=0.0, max_value=500.0, value=float(round(l0, 2)), step=0.5,
                                         help="Horizontal length from the back face of the abutment stem along the bank.", key=f"ww_len_{side_name}")
                bottom = c2.number_input(f"{side_name} Wingwall Bottom Elevation (ft)", min_value=0.0, max_value=10000.0, value=float(round(b0, 2)), step=0.25,
                                         help="Defaults to the top of the abutment footing.", key=f"ww_bot_{side_name}")
                top_start = c1.number_input(f"{side_name} Top Elevation at Abutment (ft)", min_value=0.0, max_value=10000.0, value=float(round(t0, 2)), step=0.25,
                                            help="Defaults to the top of deck.", key=f"ww_t0_{side_name}")
                top_end = c2.number_input(f"{side_name} Top Elevation at End (ft)", min_value=0.0, max_value=10000.0, value=float(round(t1, 2)), step=0.25,
                                          help="Defaults to 1 ft above the ground line at the end of the wingwall.", key=f"ww_t1_{side_name}")
                thickness = c1.number_input(f"{side_name} Wall Thickness (ft)", min_value=0.0, max_value=20.0, value=1.0, step=0.25,
                                            help="Shown as the band along the top of the wall and at the end of the wall.", key=f"ww_th_{side_name}")
                footing_thickness = c2.number_input(f"{side_name} Footing Thickness (ft, 0 = no footing)", min_value=0.0, max_value=20.0,
                                                    value=float(round(ft0, 2)), step=0.25,
                                                    help="Spread footing under the wingwall. Its top is the wingwall bottom elevation. Defaults to the abutment footing thickness.",
                                                    key=f"ww_ft_{side_name}")
                footing_toe = c1.number_input(f"{side_name} Footing Projection Past Wall End (ft)", min_value=0.0, max_value=50.0, value=2.0, step=0.25,
                                              help="How far the footing extends beyond the end of the wall.", key=f"ww_toe_{side_name}")
                wingwalls[side_name.lower()] = dict(length=length, top_start=top_start, top_end=top_end,
                                                    bottom=bottom, thickness=thickness,
                                                    footing_thickness=footing_thickness, footing_toe=footing_toe)
    include_abutment_riprap = st.checkbox("Include Abutment Riprap?", disabled=not draw_sloping_abutment,
                                          help="Fills the sloping abutment riprap layer and apron with the riprap image.")
    if include_abutment_riprap:
        with st.expander("View Or Edit Abutment Rip Rap Data"):
            riprap_rock_scale = st.number_input("Riprap rock size scale", min_value=0.1, max_value=5.0, value=1.0, step=0.1,
                                                help="1.0 sizes the rocks so the median rock (D50) is half the riprap thickness. Increase for larger rocks.")
            

       
       
        

    

    st.header("Scour Figures by Recurrence Interval")
    st.write("The figures below show the scour data for each recurrence interval. You can download each figure by clicking the download button below each plot.")
    for year in events[0]:
        if i == 0:
            recur = 0
            wse_station = wse_data['WSE 100yr Station']
            wse_elev = wse_data['WSE 100yr']
        else:
            recur = 1
            wse_station = wse_data['WSE 500yr Station']
            wse_elev = wse_data['WSE 500yr']
        event = events[0][i]
       
        main_dict = generate_figure(pier_data_dict, 
                        ground_line,
                        scour_data_df, 
                        lateral_stability,
                        wse_station, 
                        wse_elev, 
                        event,
                        recur,
                        contraction_data,
                        all_pile_elements,
                        pier_scourCone_shift,
                        line_smoothing_coeff,
                        left_tieIn_shift,
                        right_tieIn_shift,
                        left_abut_shift,
                        right_abut_shift,
                        scourCone_elev_shift,
                        left_abut_match,
                        right_abut_match,
                        cs_condition_mc,
                        smooth_gl,
                        )
       
        figure = create_Mainfigure(main_dict, 
                                   event,
                                   all_pile_elements,
                                   pier_data_dict,
                                   pile_data,
                                   wse_station, 
                                   wse_elev,
                                   ground_line,
                                   bridge_low_chord,
                                   bridge_high_chord,
                                   contraction_data,
                                   fig_width,
                                   fig_height,
                                   left_polygon_points if draw_sloping_abutment else None, 
                                   right_polygon_points if draw_sloping_abutment else None, 
                                   include_abutment_riprap and draw_sloping_abutment,
                                   riprap_rock_scale if include_abutment_riprap else 1.0,
                                   None,
                                   abutment_data_dict if draw_sloping_abutment else None,
                                   left_face_sta if draw_sloping_abutment else None,
                                   right_face_sta if draw_sloping_abutment else None,
                                   show_riprap_callouts if draw_sloping_abutment else False,
                                   filter_label if draw_sloping_abutment else "Filter",
                                   h_scale=h_scale,
                                   v_scale=v_scale,
                                   fillet_in=fillet_in,
                                   close_footings=close_footings,
                                   draw_railing=draw_railing,
                                   railing_height=railing_height,
                                   railing_post_spacing=railing_post_spacing,
                                   railing_rails=int(railing_rails),
                                   show_riprap_dimensions=show_riprap_dimensions if draw_sloping_abutment else False,
                                   wingwalls=wingwalls,
                                   font_scale=font_scale / 100.0,
                                   )
        st.pyplot(figure)
        
        
        #allow user to download the figure
        buf = io.BytesIO()
        figure.savefig(buf, format="png")
        buf.seek(0)
        figure = buf.getvalue()
        st.download_button(label=f"Download {events[0][i]} Figure", data=figure, file_name=f"scour_plot_{events[0][i]}.png")
        i+=1
     
    st.divider()
    