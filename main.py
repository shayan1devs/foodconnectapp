import streamlit as st
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langgraph.graph import StateGraph, END
from typing import TypedDict, List, Dict, Optional, Literal
from PIL import Image
import io
import base64
import json
import pandas as pd
import time
from datetime import datetime, timedelta
import os
import requests
from geopy.geocoders import Nominatim
from geopy.distance import geodesic
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

def initialize_services():
    services = {
        'supabase': None,
        'twilio': None,
        'gemini': None
    }
    
    try:
        supabase_url = os.getenv("SUPABASE_URL", "").strip()
        supabase_key = os.getenv("SUPABASE_KEY", "").strip()
        
        if supabase_url and supabase_key:
            services['supabase'] = create_client(supabase_url, supabase_key)
    except Exception as e:
        st.warning(f"Supabase connection failed: {str(e)}")
    
    try:
        twilio_account_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        twilio_auth_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        twilio_whatsapp_number = os.getenv("TWILIO_WHATSAPP_NUMBER", "").strip()
        
        if twilio_account_sid and twilio_auth_token and twilio_whatsapp_number:
            from twilio.rest import Client as TwilioClient
            services['twilio'] = TwilioClient(twilio_account_sid, twilio_auth_token)
    except Exception as e:
        st.warning(f"Twilio initialization failed: {str(e)}")
    
    try:
        google_api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        if google_api_key:
            os.environ["GOOGLE_API_KEY"] = google_api_key
            services['gemini'] = ChatGoogleGenerativeAI(model="gemini-1.5-flash", temperature=0.7)
    except Exception as e:
        st.warning(f"Google Gemini initialization failed: {str(e)}")
    
    return services

services = initialize_services()
supabase = services['supabase']
twilio_client = services['twilio']
model = services['gemini']

def initialize_tables():
    if not supabase:
        return
    
    try:
        # First check if tables exist by trying to select from them
        existing_tables = []
        try:
            supabase.table("receivers").select("*").limit(1).execute()
            existing_tables.append("receivers")
        except:
            pass
            
        try:
            supabase.table("delivery_partners").select("*").limit(1).execute()
            existing_tables.append("delivery_partners")
        except:
            pass
            
        try:
            supabase.table("suppliers").select("*").limit(1).execute()
            existing_tables.append("suppliers")
        except:
            pass
            
        try:
            supabase.table("orders").select("*").limit(1).execute()
            existing_tables.append("orders")
        except:
            pass
            
        try:
            supabase.table("nutrition_data").select("*").limit(1).execute()
            existing_tables.append("nutrition_data")
        except:
            pass
        
        # Create tables if they don't exist
        if 'receivers' not in existing_tables:
            supabase.table("receivers").insert([
                {"id": 1, "name": "Sunshine Old Age Home", "location": "Downtown", "contact": "+1234567890"},
                {"id": 2, "name": "Hope NGO", "location": "Uptown", "contact": "+1987654321"},
                {"id": 3, "name": "Community Kitchen", "location": "Midtown", "contact": "+1122334455"}
            ]).execute()
        
        if 'delivery_partners' not in existing_tables:
            supabase.table("delivery_partners").insert([
                {"id": 1, "name": "John Delivery", "location": "Downtown", "available": True, "contact": "+1555666777", "vehicle": "Bike", "capacity": "Small"},
                {"id": 2, "name": "Sarah Courier", "location": "Uptown", "available": True, "contact": "+1888999000", "vehicle": "Car", "capacity": "Medium"},
                {"id": 3, "name": "Mike Transport", "location": "Midtown", "available": True, "contact": "+1444333222", "vehicle": "Truck", "capacity": "Large"}
            ]).execute()
            
        if 'suppliers' not in existing_tables:
            supabase.table("suppliers").insert({
                "supplier_name": "Sample Supplier",
                "food_item": "Sample Food",
                "quantity": "1 kg",
                "location": "Downtown",
                "status": "available"
            }).execute()
            
        if 'orders' not in existing_tables:
            supabase.table("orders").insert({
                "supplier_id": 1,
                "food_item": "Sample Order",
                "status": "pending"
            }).execute()
            
        if 'nutrition_data' not in existing_tables:
            supabase.table("nutrition_data").insert({
                "user_data": {"sample": "data"},
                "advice": "Sample advice"
            }).execute()
            
    except Exception as e:
        st.warning(f"Database initialization error: {str(e)}")

initialize_tables()

def send_whatsapp_message(to: str, message: str):
    if not twilio_client:
        return None
        
    try:
        if not to.startswith('whatsapp:'):
            to = f'whatsapp:{to}'
            
        message = twilio_client.messages.create(
            body=message,
            from_=f'whatsapp:{os.getenv("TWILIO_WHATSAPP_NUMBER")}',
            to=to
        )
        return message.sid
    except Exception as e:
        st.warning(f"Failed to send WhatsApp message: {str(e)}")
        return None

def geocode_location(location: str):
    try:
        geolocator = Nominatim(user_agent="foodconnect")
        location = geolocator.geocode(location)
        return (location.latitude, location.longitude) if location else (None, None)
    except Exception as e:
        st.warning(f"Geocoding failed: {str(e)}")
        return (None, None)

def find_local_suppliers(food_items: List[str], location: str, radius_km: int = 10):
    try:
        mock_suppliers = []
        for item in food_items[:3]: 
            mock_suppliers.append({
                "name": f"Organic {item.capitalize()} Supplier",
                "address": f"123 {location} Main St, {location}",
                "phone": "+15551234567",
                "location": location,
                "food_items": [item],
                "source": "Mock Data"
            })
        return mock_suppliers
    except Exception as e:
        st.warning(f"Failed to find local suppliers: {str(e)}")
        return []

def generate_nutrition_advice(user_data: dict) -> str:
    if not model:
        return "AI service is currently unavailable."
    
    try:
        prompt = ChatPromptTemplate.from_template("""
        You are a certified professional nutritionist. Based on the following user information:
        - Age: {age}
        - Gender: {gender}
        - Weight: {weight} kg
        - Height: {height} cm
        - Activity Level: {activity_level}
        - Dietary Preferences: {dietary_preferences}
        - Health Conditions: {health_conditions}
        - Goals: {goals}

        Provide detailed, personalized nutrition advice including:
        1. Recommended daily calorie intake
        2. Macronutrient breakdown (carbs, proteins, fats)
        3. Specific food recommendations (list at least 5 specific foods)
        4. Foods to avoid
        5. Meal timing suggestions
        6. Hydration advice
        
        Make sure to address any health conditions mentioned and align with the user's goals.
        Provide your response in clear, professional markdown format with bullet points.
        """)
        
        chain = prompt | model | StrOutputParser()
        return chain.invoke(user_data)
    except Exception as e:
        st.warning(f"Failed to generate nutrition advice: {str(e)}")
        return "Could not generate nutrition advice at this time."

def extract_food_items(advice: str) -> List[str]:
    if not model:
        return []
    
    try:
        prompt = ChatPromptTemplate.from_template("""
        Extract ONLY the specific food items recommended in this nutrition advice. 
        Return as a JSON list with no additional text or explanation.
        
        Nutrition Advice:
        {advice}
        """)
        
        chain = prompt | model | StrOutputParser()
        foods = json.loads(chain.invoke({"advice": advice}))
        return [food.lower() for food in foods if isinstance(food, str)]
    except:
        return []

def list_food_supplier(supplier_data: dict, food_image: Optional[bytes] = None) -> dict:
    if not supabase:
        st.warning("Cannot list supplier without database connection")
        return {}
        
    try:
        supplier_data["timestamp"] = datetime.now().isoformat()
        supplier_data["status"] = "available"
        
        if "available_until" in supplier_data:
            available_until = supplier_data["available_until"]
            if hasattr(available_until, 'strftime'):
                supplier_data["available_until"] = datetime.combine(
                    available_until, 
                    datetime.min.time()
                ).isoformat()
        
        if food_image:
            supplier_data["image"] = base64.b64encode(food_image.getvalue()).decode('utf-8')
        
        result = supabase.table("suppliers").insert(supplier_data).execute()
        if result.data:
            supplier_data["id"] = result.data[0]["id"]
            return supplier_data
        return {}
    except Exception as e:
        st.warning(f"Failed to list food supplier: {str(e)}")
        return {}

def place_order(order_data: dict) -> dict:
    if not supabase:
        st.warning("Cannot place order without database connection")
        return {}
        
    try:
        order_data["timestamp"] = datetime.now().isoformat()
        order_data["status"] = "pending"
        
        try:
            result = supabase.table("delivery_partners").select("*").eq("available", True).eq("location", order_data["location"]).execute()
            available_partners = result.data
        except:
            available_partners = []
        
        if available_partners:
            partner = min(available_partners, key=lambda x: (
                0 if x["capacity"] == "Large" else 
                1 if x["capacity"] == "Medium" else 2
            ))
            
            order_data.update({
                "delivery_partner_id": partner["id"],
                "delivery_partner_name": partner["name"],
                "delivery_partner_contact": partner["contact"],
                "status": "assigned",
                "assigned_at": datetime.now().isoformat()
            })
            
            try:
                supabase.table("delivery_partners").update({"available": False}).eq("id", partner["id"]).execute()
            except:
                pass
            
        try:
            result = supabase.table("orders").insert(order_data).execute()
            if result.data:
                order_data["id"] = result.data[0]["id"]
                
                try:
                    supplier_msg = (
                        f"New Order #{order_data['id']}\n"
                        f"Item: {order_data['food_item']}\n"
                        f"Quantity: {order_data['quantity']}\n"
                        f"From: {order_data['receiver_name']}\n"
                        f"Delivery Partner: {order_data.get('delivery_partner_name', 'to be assigned')}\n"
                        f"Pickup Time: {order_data['pickup_time']}\n"
                        f"Location: {order_data['location']}\n\n"
                        f"Thank you for using FoodConnect!"
                    )
                    
                    receiver_msg = (
                        f"Order Confirmed #{order_data['id']}\n"
                        f"Item: {order_data['food_item']}\n"
                        f"Quantity: {order_data['quantity']}\n"
                        f"Supplier: {order_data['supplier_name']}\n"
                        f"Estimated Delivery: {'Within 2 hours' if order_data.get('delivery_partner_name') else 'Pending assignment'}\n"
                        f"Delivery Partner: {order_data.get('delivery_partner_name', 'to be assigned')}\n\n"
                        f"Thank you for using FoodConnect!"
                    )
                    
                    send_whatsapp_message(order_data["supplier_contact"], supplier_msg)
                    
                    receiver_contact = order_data.get("receiver_contact") or order_data.get("receiver_phone")
                    if receiver_contact:
                        send_whatsapp_message(receiver_contact, receiver_msg)
                except:
                    pass
                
                return order_data
        except Exception as e:
            st.warning(f"Order creation failed: {str(e)}")
            
        return {}
    except Exception as e:
        st.warning(f"Failed to place order: {str(e)}")
        return {}

class NutritionState(TypedDict):
    user_data: dict
    nutrition_advice: Optional[str]
    recommended_suppliers: Optional[List[dict]]
    local_suppliers: Optional[List[dict]]

def analyze_user_data(state: NutritionState) -> NutritionState:
    user_data = state['user_data']
    advice = generate_nutrition_advice(user_data)
    return {"nutrition_advice": advice}

def match_with_suppliers(state: NutritionState) -> NutritionState:
    advice = state['nutrition_advice']
    food_items = extract_food_items(advice)
    location = state['user_data'].get('location', 'Downtown')
    
    db_suppliers = []
    if supabase:
        try:
            for item in food_items:
                result = supabase.table("suppliers").select("*").ilike("food_item", f"%{item}%").eq("location", location).eq("status", "available").limit(5).execute()
                db_suppliers.extend(result.data if result.data else [])
        except:
            pass
    
    local_suppliers = find_local_suppliers(food_items, location)
    
    return {
        "recommended_suppliers": db_suppliers,
        "local_suppliers": local_suppliers
    }

nutrition_workflow = StateGraph(NutritionState)
nutrition_workflow.add_node("analyze_data", analyze_user_data)
nutrition_workflow.add_node("match_suppliers", match_with_suppliers)
nutrition_workflow.add_edge("analyze_data", "match_suppliers")
nutrition_workflow.add_edge("match_suppliers", END)
nutrition_workflow.set_entry_point("analyze_data")
nutrition_agent = nutrition_workflow.compile()

st.title("FoodConnect AI")
st.markdown("""
**Personalized Nutrition & Surplus Food Redistribution Platform**
- Get AI-powered nutrition advice from certified professionals
- Connect with local suppliers for healthy ingredients
- Redistribute surplus food to those in need
""")

tab1, tab2, tab3, tab4 = st.tabs([
    "Nutrition Advisor", 
    "Supplier Marketplace", 
    "Receiver Marketplace",
    "Local Suppliers"
])

with tab1:
    st.header("Personalized Nutrition Advisor")
    
    with st.form("nutrition_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("Personal Information")
            age = st.number_input("Age", min_value=1, max_value=120, value=30)
            gender = st.selectbox("Gender", ["Male", "Female", "Other"])
            weight = st.number_input("Weight (kg)", min_value=30, max_value=200, value=70)
            height = st.number_input("Height (cm)", min_value=100, max_value=250, value=170)
            location = st.text_input("Your Location (City/Area)", value="Downtown")
            
        with col2:
            st.subheader("Health & Preferences")
            activity_level = st.selectbox("Activity Level", 
                ["Sedentary", "Lightly Active", "Moderately Active", "Very Active", "Extremely Active"])
            dietary_preferences = st.multiselect("Dietary Preferences", 
                ["Vegetarian", "Vegan", "Gluten-Free", "Dairy-Free", "Keto", "Paleo"])
            health_conditions = st.text_input("Health Conditions (comma separated)", 
                value="None", help="E.g. Diabetes, Hypertension")
            goals = st.selectbox("Primary Goal", 
                ["Weight Loss", "Weight Gain", "Maintenance", "Muscle Building", "Improved Energy"])
        
        submitted = st.form_submit_button("Get Nutrition Advice")
        
        if submitted:
            user_data = {
                "age": age,
                "gender": gender,
                "weight": weight,
                "height": height,
                "activity_level": activity_level,
                "dietary_preferences": ", ".join(dietary_preferences) if dietary_preferences else "None",
                "health_conditions": health_conditions,
                "goals": goals,
                "location": location
            }
            
            with st.spinner("Generating personalized nutrition advice..."):
                try:
                    result = nutrition_agent.invoke({"user_data": user_data})
                    if supabase:
                        try:
                            supabase.table("nutrition_data").insert({
                                "timestamp": datetime.now().isoformat(),
                                "user_data": user_data,
                                "advice": result['nutrition_advice'],
                                "suppliers": result.get('recommended_suppliers', []),
                                "local_suppliers": result.get('local_suppliers', [])
                            }).execute()
                        except Exception as e:
                            st.warning(f"Failed to save nutrition data: {str(e)}")
                    st.success("Nutrition advice generated successfully!")
                    st.markdown(result['nutrition_advice'])
                    
                    if result.get('recommended_suppliers'):
                        st.subheader("Recommended Local Suppliers (Our Platform)")
                        suppliers_df = pd.DataFrame(result['recommended_suppliers'])
                        st.dataframe(suppliers_df[['supplier_name', 'business_name', 'food_item', 'location', 'contact']])
                    
                    if result.get('local_suppliers'):
                        st.subheader("Local Organic Suppliers")
                        for supplier in result['local_suppliers']:
                            with st.expander(f"{supplier['name']} - {supplier.get('address', '')}"):
                                st.write(f"Address: {supplier.get('address')}")
                                st.write(f"Phone: {supplier.get('phone', 'Not available')}")
                                st.write(f"Recommended For: {', '.join(supplier['food_items'])}")
                except Exception as e:
                    st.error(f"Failed to generate advice: {str(e)}")

with tab4:
    st.header("Local Organic Suppliers")
    st.markdown("Discover organic food suppliers near you based on your nutrition plan")
    
    try:
        if supabase:
            latest_nutrition = supabase.table("nutrition_data").select("*").order("timestamp", desc=True).limit(1).execute()
            if latest_nutrition.data and latest_nutrition.data[0].get('local_suppliers'):
                st.subheader("Local Organic Suppliers")
                for supplier in latest_nutrition.data[0]['local_suppliers']:
                    with st.expander(f"{supplier['name']} - {supplier.get('address', '')}"):
                        st.write(f"Address: {supplier.get('address')}")
                        st.write(f"Phone: {supplier.get('phone', 'Not available')}")
                        st.write(f"Recommended For: {', '.join(supplier['food_items'])}")
            else:
                st.info("No local suppliers found. Try getting nutrition advice first.")
        else:
            st.info("Database connection required to view local suppliers")
    except Exception as e:
        st.warning(f"Failed to display local suppliers: {str(e)}")

with tab2:
    st.header("Supplier Marketplace")
    st.markdown("List your surplus food items for NGOs and old age homes to request")
    
    with st.expander("List Your Surplus Food", expanded=False):
        with st.form("supplier_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            
            with col1:
                supplier_name = st.text_input("Your Name *", key="sup_name", help="Required field")
                business_name = st.text_input("Business Name (if applicable)", key="sup_biz")
                food_item = st.text_input("Food Item *", key="sup_item", help="Required field")
                quantity = st.text_input("Amount Available *", help="E.g., 5 kg, 10 plates, 3 boxes", key="sup_qty")
                location = st.text_input("Location (Address/Area) *", key="sup_loc", help="Required field")
                
            with col2:
                contact = st.text_input("Contact Number (with country code) *", 
                                      key="sup_contact", 
                                      help="Required field - include country code (e.g., +1 for US)")
                available_until = st.date_input("Available Until *", 
                    min_value=datetime.today().date(), 
                    key="sup_until",
                    help="Required field")
                pickup_time = st.time_input("Preferred Pickup Time *", 
                    value=datetime.strptime("12:00", "%H:%M").time(),
                    key="sup_time",
                    help="Required field")
                food_image = st.file_uploader("Upload Image of Food Item", 
                    type=["jpg", "png", "jpeg"], key="sup_img")
                
                # Get receivers list safely
                receivers = []
                if supabase:
                    try:
                        receivers = [r['name'] for r in supabase.table("receivers").select("*").execute().data]
                    except:
                        pass
                
                receivers = st.multiselect("Preferred Receivers (optional)", 
                    receivers,
                    help="Select organizations you'd like to donate to",
                    key="sup_recv")
            
            submit_button = st.form_submit_button("List Food Item")
            
            if submit_button:
                if not all([supplier_name, food_item, quantity, location, contact]):
                    st.error("Please fill in all required fields (marked with *)")
                else:
                    supplier_data = {
                        "supplier_name": supplier_name,
                        "business_name": business_name,
                        "food_item": food_item,
                        "quantity": quantity,
                        "location": location,
                        "contact": contact,
                        "available_until": datetime.combine(available_until, datetime.min.time()).isoformat(),
                        "pickup_time": pickup_time.strftime("%H:%M"),
                        "preferred_receivers": receivers,
                        "status": "available"
                    }
                    
                    with st.spinner("Listing your food item..."):
                        supplier = list_food_supplier(supplier_data, food_image)
                        if supplier:
                            st.success(f"Successfully listed {food_item}! NGOs will now be able to see and request your donation.")
    
    st.subheader("Currently Listed Food Items")
    if supabase:
        try:
            suppliers = supabase.table("suppliers").select("*").eq("status", "available").order("timestamp", desc=True).execute().data
            if suppliers:
                for supplier in suppliers:
                    with st.expander(f"{supplier['food_item']} - {supplier.get('business_name', supplier['supplier_name'])}"):
                        col1, col2 = st.columns([1, 2])
                        
                        with col1:
                            if supplier.get('image'):
                                try:
                                    img_bytes = base64.b64decode(supplier['image'])
                                    st.image(Image.open(io.BytesIO(img_bytes)), 
                                            caption=supplier['food_item'], width=200)
                                except:
                                    st.image(Image.new('RGB', (200, 200), color='gray'), 
                                            caption="Image not available", width=200)
                            else:
                                st.image(Image.new('RGB', (200, 200), color='gray'), 
                                        caption="No image provided", width=200)
                        
                        with col2:
                            st.write(f"Supplier: {supplier['supplier_name']}")
                            if supplier.get('business_name'):
                                st.write(f"Business: {supplier['business_name']}")
                            st.write(f"Quantity Available: {supplier['quantity']}")
                            st.write(f"Location: {supplier['location']}")
                            try:
                                available_date = datetime.fromisoformat(supplier['available_until']).date() if 'available_until' in supplier else None
                                st.write(f"Available Until: {available_date.strftime('%Y-%m-%d') if available_date else 'Not specified'}")
                            except:
                                st.write(f"Available Until: Not specified")
                            st.write(f"Contact: {supplier['contact']}")
            else:
                st.info("No food items listed yet. Be the first to list your surplus food!")
        except Exception as e:
            st.warning(f"Failed to load suppliers: {str(e)}")
    else:
        st.warning("Database connection required to view suppliers")

with tab3:
    st.header("Receiver Marketplace")
    st.markdown("Browse available surplus food from local suppliers")
    
    if not supabase:
        st.warning("Database connection required to view receiver marketplace")
    else:
        try:
            # Get unique locations safely
            locations = ["All"]
            try:
                locations.extend(list(set(s['location'] for s in supabase.table("suppliers").select("location").execute().data)))
            except:
                pass
                
            location_filter = st.selectbox("Filter by Location", locations)
            
            suppliers = []
            try:
                suppliers = supabase.table("suppliers").select("*").eq("status", "available").execute().data
            except:
                pass
                
            if location_filter != "All":
                suppliers = [s for s in suppliers if s['location'] == location_filter]
            
            if suppliers:
                for supplier in suppliers:
                    with st.expander(f"{supplier['food_item']} - {supplier.get('business_name', supplier['supplier_name'])}"):
                        col1, col2 = st.columns([1, 2])
                        
                        with col1:
                            if supplier.get('image'):
                                try:
                                    img_bytes = base64.b64decode(supplier['image'])
                                    st.image(Image.open(io.BytesIO(img_bytes)), 
                                            caption=supplier['food_item'], width=200)
                                except:
                                    st.image(Image.new('RGB', (200, 200), color='gray'), 
                                            caption="Image not available", width=200)
                            else:
                                st.image(Image.new('RGB', (200, 200), color='gray'), 
                                        caption="No image provided", width=200)
                        
                        with col2:
                            st.write(f"Supplier: {supplier['supplier_name']}")
                            if supplier.get('business_name'):
                                st.write(f"Business: {supplier['business_name']}")
                            st.write(f"Quantity Available: {supplier['quantity']}")
                            st.write(f"Location: {supplier['location']}")
                            try:
                                available_date = datetime.fromisoformat(supplier['available_until']).date() if 'available_until' in supplier else None
                                st.write(f"Available Until: {available_date.strftime('%Y-%m-%d') if available_date else 'Not specified'}")
                            except:
                                st.write(f"Available Until: Not specified")
                            st.write(f"Contact: {supplier['contact']}")
                            
                            with st.form(key=f"order_form_{supplier['id']}"):
                                # Get receivers list safely
                                receivers = []
                                try:
                                    receivers = [r['name'] for r in supabase.table("receivers").select("*").execute().data]
                                except:
                                    pass
                                    
                                receiver = st.selectbox("Your Organization *", 
                                    receivers,
                                    key=f"receiver_{supplier['id']}",
                                    help="Required field")
                                quantity = st.text_input("Quantity Needed *", 
                                    key=f"quantity_{supplier['id']}",
                                    help=f"Available: {supplier['quantity']} (Required field)")
                                contact = st.text_input("Contact Number *", 
                                    key=f"contact_{supplier['id']}",
                                    help="Required field - include country code (e.g., +1 for US)")
                                notes = st.text_area("Special Instructions", 
                                    key=f"notes_{supplier['id']}")
                                
                                submitted = st.form_submit_button("Request Food")
                                
                                if submitted:
                                    if not all([receiver, quantity, contact]):
                                        st.error("Please fill in all required fields (marked with *)")
                                    else:
                                        try:
                                            receiver_data = None
                                            try:
                                                receiver_data = supabase.table("receivers").select("*").eq("name", receiver).limit(1).execute().data[0]
                                            except:
                                                st.error("Failed to fetch receiver details")
                                                
                                                
                                            order_data = {
                                                "supplier_id": supplier['id'],
                                                "supplier_name": supplier['supplier_name'],
                                                "supplier_contact": supplier['contact'],
                                                "business_name": supplier.get('business_name'),
                                                "food_item": supplier['food_item'],
                                                "quantity": quantity,
                                                "receiver_id": receiver_data['id'],
                                                "receiver_name": receiver_data['name'],
                                                "receiver_contact": contact,
                                                "receiver_location": receiver_data['location'],
                                                "location": supplier['location'],
                                                "notes": notes,
                                                "pickup_time": supplier['pickup_time']
                                            }
                                            
                                            with st.spinner("Processing your request..."):
                                                order = place_order(order_data)
                                                
                                                if order:
                                                    if order.get('status') == 'assigned':
                                                        st.success("Order placed successfully! Delivery partner assigned.")
                                                        st.json({
                                                            "Order ID": str(order['id']),
                                                            "Status": "Assigned",
                                                            "Delivery Partner": order.get('delivery_partner_name', 'None'),
                                                            "Contact": order.get('delivery_partner_contact', 'None'),
                                                            "Estimated Delivery": "Within 2 hours" if order.get('delivery_partner_name') else "Pending assignment"
                                                        })
                                                    else:
                                                        st.warning("Order received but no delivery partner available yet. We'll notify you when one is assigned.")
                                        except Exception as e:
                                            st.error(f"Failed to place order: {str(e)}")
            else:
                st.info("No surplus food available at the moment. Please check back later.")
        except Exception as e:
            st.error(f"Failed to load receiver marketplace: {str(e)}")

if st.query_params.get("view") == "delivery":
    st.header("Delivery Partner Dashboard")
    
    if not supabase:
        st.warning("Database connection required for delivery dashboard")
    else:
        try:
            # Get delivery partners safely
            partners = []
            try:
                partners = supabase.table("delivery_partners").select("*").execute().data
            except:
                st.error("Failed to load delivery partners")
                
            if not partners:
                st.error("No delivery partners found")
                
            partner_id = st.selectbox("Select Your ID", 
                [f"{p['id']} - {p['name']}" for p in partners])
            partner_id = int(partner_id.split(" - ")[0])
            
            # Get partner orders safely
            partner_orders = []
            try:
                partner_orders = supabase.table("orders").select("*").eq("delivery_partner_id", partner_id).in_("status", ["assigned", "picked_up"]).order("timestamp", desc=True).execute().data
            except:
                st.error("Failed to load partner orders")
            
            st.subheader("Your Assigned Deliveries")
            
            if partner_orders:
                for order in partner_orders:
                    with st.expander(f"Order #{order['id']} - {order['food_item']} ({order['status']})"):
                        st.write(f"From: {order['supplier_name']} ({order['supplier_contact']})")
                        st.write(f"To: {order['receiver_name']} ({order['receiver_contact']})")
                        st.write(f"Item: {order['food_item']} ({order['quantity']})")
                        st.write(f"Pickup Location: {order['location']}")
                        st.write(f"Delivery Location: {order['receiver_location']}")
                        st.write(f"Status: {order['status']}")
                        st.write(f"Pickup Time: {order['pickup_time']}")
                        
                        col1, col2 = st.columns(2)
                        with col1:
                            if order['status'] == 'assigned' and st.button(f"Mark as Picked Up", key=f"pickup_{order['id']}"):
                                try:
                                    supabase.table("orders").update({
                                        "status": "picked_up", 
                                        "picked_up_at": datetime.now().isoformat()
                                    }).eq("id", order['id']).execute()
                                    
                                    try:
                                        pickup_msg = (
                                            f"Order Update #{order['id']}\n"
                                            f"Your order has been picked up by the delivery partner!\n"
                                            f"Item: {order['food_item']}\n"
                                            f"Quantity: {order['quantity']}\n"
                                            f"Supplier: {order['supplier_name']}\n"
                                            f"Delivery Partner: {order.get('delivery_partner_name', '')} ({order.get('delivery_partner_contact', '')})\n\n"
                                            f"Estimated delivery within 1 hour. Thank you for using FoodConnect!"
                                        )
                                        send_whatsapp_message(order['receiver_contact'], pickup_msg)
                                    except:
                                        pass
                                    
                                    st.success("Pickup confirmed!")
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Failed to update order status: {str(e)}")
                        
                        with col2:
                            if order['status'] == 'picked_up' and st.button(f"Mark as Delivered", key=f"deliver_{order['id']}"):
                                try:
                                    supabase.table("orders").update({
                                        "status": "delivered", 
                                        "delivered_at": datetime.now().isoformat()
                                    }).eq("id", order['id']).execute()
                                    
                                    try:
                                        supabase.table("delivery_partners").update({
                                            "available": True
                                        }).eq("id", partner_id).execute()
                                    except:
                                        pass
                                    
                                    try:
                                        delivery_msg = (
                                            f"Delivery Complete #{order['id']}\n"
                                            f"{order['food_item']} has been delivered to {order['receiver_name']}\n"
                                            f"Quantity: {order['quantity']}\n"
                                            f"Delivered at: {datetime.now().strftime('%H:%M')}\n\n"
                                            f"Thank you for using FoodConnect!"
                                        )
                                        
                                        send_whatsapp_message(order['supplier_contact'], delivery_msg)
                                        send_whatsapp_message(order['receiver_contact'], delivery_msg)
                                    except:
                                        pass
                                    
                                    st.success("Delivery confirmed! You're now available for new assignments.")
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Failed to update delivery status: {str(e)}")
            else:
                st.info("No deliveries assigned to you yet.")
        except Exception as e:
            st.error(f"Failed to load delivery dashboard: {str(e)}")