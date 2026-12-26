Product Requirements Document (PRD)

Clothify Luxury Fashion Marketplace

1. Product Overview

Clothify is a luxury fashion marketplace web application that allows customers to browse fashion products, manage shopping carts, place orders, and manage their accounts.

The platform supports two primary user roles: Buyers and Sellers. It aims to provide a convenient online shopping experience through a modern interface and essential e-commerce functionality.

Product Type: Web-based E-commerce Marketplace
Target Users: Buyers and Sellers
Frontend: React, TypeScript, Vite, Tailwind CSS
Backend: FastAPI, Python
Database: PostgreSQL / SQLite (depending on environment)

2. User Roles

Buyer

Browse available products.

View product details.

Add products to the shopping cart.

Register and log in.

Proceed through the checkout workflow.

View order history and order details.

Manage account profile information.

Seller

Seller-related backend functionality exists in the current project.

Seller-facing frontend functionality is incomplete or requires further verification.

Do not assume that a complete Seller Dashboard is available.

3. Core Functional Requirements

3.1 Product Browsing

Users can access the product listing page.

Users can view available product information.

Users can open individual product detail pages.

Product listing and detail information should reflect the data available to the frontend.

3.2 Shopping Cart

Users can add products to the cart.

Users can review products in the cart.

Users can interact with cart items before checkout.

3.3 User Authentication

Users can register an account.

Users can log in.

The system supports Buyer and Seller roles at the backend level.

Authenticated users can access account-related functionality.

3.4 Checkout and Orders

Users can proceed through the checkout workflow.

The backend provides order creation functionality.

Users can retrieve their order history.

Users can view individual order details.

Payment-related functionality includes simulated payment and payment-slip upload endpoints.

Actual availability and completeness of each workflow must be verified against the current implementation.

3.5 User Profile

Users can view account profile information.

Users can update supported profile information.

4. Main User Workflows

Product Browsing Workflow

User opens the Products page.

User browses the available product listings.

User selects a product.

System displays the Product Detail page.

Shopping Workflow

User selects a product.

User adds the product to the cart.

User reviews the cart.

User proceeds to checkout.

Authentication Workflow

User opens Login or Register.

User enters the required information.

System processes the authentication request.

User receives the corresponding success or error result.

Order Management Workflow

User completes the supported order workflow.

System creates an order through the backend.

User accesses My Orders.

User selects an order to view its details.

5. System Architecture

Clothify consists of three main layers:

Frontend: React and TypeScript application responsible for the user interface and user interactions.

Backend: FastAPI application responsible for API endpoints, authentication, business logic, and order processing.

Database: PostgreSQL or SQLite, depending on the configured environment, for persistent application data.